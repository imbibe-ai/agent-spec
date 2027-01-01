"""Scripted models: run any target without a real LLM.

A script says, per agent, what the model does on each turn: call tools,
hand off, or give a final answer. Every target turns the same script into
its own fake model, so the conformance suite and offline evals can compare
targets exactly.

Example::

    script = Script({
        "researcher": [Call("tool:citation-formatter", {"title": "T", "authors": ["A"], "year": 2024}),
                       Final({"papers": []})],
        "writer": lambda run: Final({"summary": "…"}),
    }, usage=(120, 30))   # optional: tokens each model call reports
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Union

from .context import AgentRun, RunError


@dataclass
class Call:
    tool: str  # tool:x, mcp:server/tool, skill:load
    args: dict[str, Any] = field(default_factory=dict)


@dataclass
class Transfer:
    agent: str
    message: str = ""


@dataclass
class Final:
    output: Any


Turn = Union[Call, list[Call], Transfer, Final]
Policy = Union[list[Turn], Callable[[AgentRun], Turn]]


class Script:
    def __init__(self, policies: dict[str, Policy], *, default: Callable[[AgentRun], Turn] | None = None,
                 usage: tuple[int, int] | None = None):
        self.policies = policies
        self.default = default
        #: Tokens (input, output) each scripted model call reports, through each framework's own usage fields.
        self.usage = usage

    def next(self, run: AgentRun) -> Turn:
        p = self.policies.get(run.agent)
        if p is None:
            if self.default is None:
                raise RunError(f"the script has no turns for agent {run.agent!r}")
            turn = self.default(run)
        elif callable(p):
            turn = p(run)
        else:
            if run.turn >= len(p):
                raise RunError(f"the script for agent {run.agent!r} has no turn {run.turn + 1}")
            turn = p[run.turn]
        run.turn += 1
        return turn

    @staticmethod
    def calls(turn: Turn) -> list[Call]:
        if isinstance(turn, Call):
            return [turn]
        if isinstance(turn, list):
            return turn
        return []
