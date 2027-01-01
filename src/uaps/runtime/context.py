"""Run-time records shared by every target: traces, approvals and errors.

Every target records the same events (agent runs, tool calls, approvals,
workflow steps) so evaluation and conformance tests can compare targets.
"""
from __future__ import annotations

import itertools
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Literal, Protocol


class RunError(Exception):
    """A run failed in a way the spec defines (tool error, denied approval, step failure)."""


class ApprovalDenied(RunError):
    pass


class LimitExceeded(RunError):
    pass


class UnsupportedFeature(RunError):
    pass


@dataclass
class TraceEvent:
    kind: str  # agent.start | agent.end | tool.call | tool.result | tool.error | approval | handoff | step.start | step.end | guardrail
    name: str
    data: dict[str, Any] = field(default_factory=dict)
    at: float = field(default_factory=time.monotonic)

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "name": self.name, "data": self.data}


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0

    def add(self, other: "Usage") -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.cost_usd += other.cost_usd


@dataclass
class RunTrace:
    events: list[TraceEvent] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)

    def add(self, kind: str, name: str, **data: Any) -> TraceEvent:
        ev = TraceEvent(kind, name, data)
        self.events.append(ev)
        return ev

    def of(self, kind: str) -> list[TraceEvent]:
        return [e for e in self.events if e.kind == kind]

    def tool_calls(self) -> list[str]:
        return [e.name for e in self.of("tool.call")]

    def to_list(self) -> list[dict[str, Any]]:
        return [e.to_dict() for e in self.events]


@dataclass
class ApprovalRequest:
    """Something a person must say yes to: a tool call or a human workflow step."""

    kind: Literal["tool", "step"]
    name: str  # tool ref or step id
    prompt: str
    payload: dict[str, Any] = field(default_factory=dict)
    agent: str | None = None
    step_kind: str | None = None  # approve | input | review, for steps
    input_schema: dict[str, Any] | None = None


@dataclass
class ApprovalDecision:
    approved: bool
    comment: str | None = None
    value: Any = None  # for human steps of kind input

    def as_output(self, kind: str | None) -> Any:
        if kind == "input":
            return self.value
        out: dict[str, Any] = {"approved": self.approved}
        if self.comment:
            out["comment"] = self.comment
        return out


class ApprovalHandler(Protocol):
    def __call__(self, request: ApprovalRequest) -> ApprovalDecision: ...


def deny_all(request: ApprovalRequest) -> ApprovalDecision:
    """The default: nothing that needs a human runs without one."""
    return ApprovalDecision(False, "no approval handler configured")


def approve_all(request: ApprovalRequest) -> ApprovalDecision:
    """For tests and trusted local runs only."""
    return ApprovalDecision(True, value={})


class ScriptedApprovals:
    """Answers by name (tool ref or step id); records every request. For tests and evals."""

    def __init__(self, answers: dict[str, bool | ApprovalDecision] | None = None, default: bool = False):
        self.answers = answers or {}
        self.default = default
        self.requests: list[ApprovalRequest] = []

    def __call__(self, request: ApprovalRequest) -> ApprovalDecision:
        self.requests.append(request)
        a = self.answers.get(request.name, self.default)
        return a if isinstance(a, ApprovalDecision) else ApprovalDecision(bool(a), value={})


def console_approvals(request: ApprovalRequest) -> ApprovalDecision:  # pragma: no cover - interactive
    import json

    print(f"\n[approval] {request.prompt}")
    if request.payload:
        print(json.dumps(request.payload, indent=2, default=str)[:2000])
    if request.step_kind == "input":
        raw = input("value (JSON): ")
        return ApprovalDecision(True, value=json.loads(raw) if raw.strip() else None)
    ans = input("approve? [y/N] ").strip().lower()
    return ApprovalDecision(ans in ("y", "yes"))


@dataclass
class AgentRun:
    """One run of one agent: its input, what it did, and the limits that apply."""

    agent: str
    input: Any
    trace: RunTrace
    approvals: ApprovalHandler
    max_tool_calls: int | None = None
    max_tokens: int | None = None
    tool_calls: int = 0
    approved_once: set[str] = field(default_factory=set)
    handoff_output: Any = None
    handoff_to: str | None = None
    turn: int = 0
    usage: Usage = field(default_factory=Usage)
    #: Set when a limit stops the run, so the engine can raise it even if the framework swallowed it.
    aborted: Exception | None = None
    run_id: int = field(default_factory=lambda: next(_RUN_IDS))

    def record_usage(self, input_tokens: Any, output_tokens: Any) -> None:
        """Add the tokens of one model call and stop the run once maxTokensPerRun is passed."""
        self.usage.input_tokens += int(input_tokens or 0)
        self.usage.output_tokens += int(output_tokens or 0)
        used = self.usage.input_tokens + self.usage.output_tokens
        if self.max_tokens is not None and used > self.max_tokens and self.aborted is None:
            self.trace.add("limit", "maxTokensPerRun", agent=self.agent, run=self.run_id, used=used, limit=self.max_tokens)
            self.aborted = LimitExceeded(f"agent {self.agent!r} exceeded maxTokensPerRun={self.max_tokens} (used {used})")
            raise self.aborted

    def tool_results(self) -> list[dict[str, Any]]:
        """Tool results recorded during this run, oldest first."""
        return [e.data for e in self.trace.events if e.kind == "tool.result" and e.data.get("agent") == self.agent and e.data.get("run") == self.run_id]


_RUN_IDS = itertools.count(1)

ModelFactory = Callable[[AgentRun], Any]
