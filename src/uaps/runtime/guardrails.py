"""Built-in guardrails. Every target applies them in the reference runtime, before and after the agent runs."""
from __future__ import annotations

import json
import re
from typing import Any, Callable

from ..loader import Loaded, ProjectBundle
from ..models import Agent
from .context import AgentRun, RunError


class GuardrailBlocked(RunError):
    pass


_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"(?<!\w)(?:\+?\d[\d ().-]{7,}\d)(?!\w)")
_SECRET = re.compile(r"\bsk-[A-Za-z0-9_-]{16,}|\bAKIA[0-9A-Z]{16}\b|-----BEGIN [A-Z ]*PRIVATE KEY-----|\bgh[pousr]_[A-Za-z0-9]{30,}")


def _map_strings(value: Any, fn: Callable[[str], str]) -> Any:
    if isinstance(value, str):
        return fn(value)
    if isinstance(value, dict):
        return {k: _map_strings(v, fn) for k, v in value.items()}
    if isinstance(value, list):
        return [_map_strings(v, fn) for v in value]
    return value


def _text(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, default=str)


def pii_redaction(value: Any) -> tuple[bool, Any]:
    redacted = _map_strings(value, lambda s: _PHONE.sub("[redacted phone]", _EMAIL.sub("[redacted email]", s)))
    return redacted == value, redacted


def no_secrets(value: Any) -> tuple[bool, Any]:
    return not _SECRET.search(_text(value)), value


def max_length(limit: int) -> Callable[[Any], tuple[bool, Any]]:
    def check(value: Any) -> tuple[bool, Any]:
        return len(_text(value)) <= limit, value
    return check


BUILTIN: dict[str, Callable[[Any], tuple[bool, Any]]] = {
    "builtin/pii-redaction": pii_redaction,
    "builtin/no-secrets": no_secrets,
}


def apply(bundle: ProjectBundle, agent: Loaded[Agent], stage: str, value: Any, run: AgentRun) -> Any:
    """Run the agent's guardrails for one stage. Returns the (possibly redacted) value or raises GuardrailBlocked."""
    from ..policy import effective_guardrails

    for g in effective_guardrails(bundle, agent.doc):
        if g.stage != stage:
            continue
        check = BUILTIN.get(g.name)
        if check is None:
            raise RunError(f"guardrail {g.name!r} is not a built-in; built-ins are {', '.join(BUILTIN)}")
        ok, new = check(value)
        run.trace.add("guardrail", g.name, agent=agent.name, stage=stage, ok=ok, action=g.on_fail)
        if ok:
            continue
        if g.on_fail == "block":
            raise GuardrailBlocked(f"guardrail {g.name} blocked the {stage} of agent {agent.name!r}")
        if g.on_fail == "redact":
            value = new
    return value
