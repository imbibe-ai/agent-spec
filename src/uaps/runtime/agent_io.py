"""How agents see their input and how their final answer becomes structured output."""
from __future__ import annotations

import json
import re
from typing import Any

from jsonschema import Draft202012Validator

from ..loader import Loaded, ProjectBundle
from ..models import Agent
from .context import RunError
from .tools import skills_preamble


class OutputError(RunError):
    pass


def system_instructions(bundle: ProjectBundle, agent: Loaded[Agent], *, json_output: bool) -> str:
    """The system prompt every target uses: instructions, role, skills and (if the target needs it) the output format."""
    a = agent.doc.spec
    text = bundle.instructions_text(agent) or ""
    head = [f"Role: {a.role}"]
    if a.goal:
        head.append(f"Goal: {a.goal}")
    if a.responsibilities:
        head.append("Responsibilities:\n" + "\n".join(f"- {r}" for r in a.responsibilities))
    out = text.strip() + "\n\n" + "\n".join(head)
    out += skills_preamble(bundle, agent)
    if a.memory and a.memory.long_term and a.memory.long_term.enabled:
        from .memory import MEMORY_PREAMBLE

        out += MEMORY_PREAMBLE
    if json_output and a.output:
        out += (
            "\n\n## Output format\nReply with only one JSON object, no prose and no code fences, that matches this JSON Schema:\n"
            + json.dumps(a.output, sort_keys=True)
        )
    return out.strip()


def input_message(value: Any) -> str:
    """Agent input as the user message: JSON for structured input, the text itself otherwise."""
    if isinstance(value, str):
        return value
    return json.dumps(value, sort_keys=True, default=str)


_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)


def extract_json(text: str) -> Any:
    """Parse a JSON value from model text, tolerating code fences and prose around one object."""
    t = text.strip()
    m = _FENCE.match(t)
    if m:
        t = m.group(1)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    start, end = t.find("{"), t.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(t[start : end + 1])
        except json.JSONDecodeError:
            pass
    raise OutputError("the agent's answer is not valid JSON")


def parse_output(raw: Any, schema: dict[str, Any] | None) -> Any:
    """Turn a target's final answer into the agent's output and check it against the output schema."""
    value = raw
    if schema:
        if isinstance(raw, str):
            value = extract_json(raw)
        elif hasattr(raw, "model_dump"):
            value = raw.model_dump()
        errors = sorted(Draft202012Validator(schema).iter_errors(value), key=str)
        if errors:
            raise OutputError(f"the agent's answer does not match its output schema: {errors[0].message}")
    elif isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
    return value


def check_input(agent: Loaded[Agent], value: Any) -> Any:
    schema = agent.doc.spec.input
    if not schema:
        return value
    if isinstance(value, dict):
        props = schema.get("properties", {}) or {}
        value = {**{k: p["default"] for k, p in props.items() if isinstance(p, dict) and "default" in p and k not in value}, **value}
    errors = sorted(Draft202012Validator(schema).iter_errors(value), key=str)
    if errors:
        raise RunError(f"input for agent {agent.name!r} does not match its input schema: {errors[0].message}")
    return value
