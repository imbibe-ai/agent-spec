"""The UAPS conformance suite for build targets (SPECIFICATION.md section 11).

Every scenario runs one agent or workflow of the bundled conformance project
on a target with a scripted model, and checks the output, tool calls,
approvals, step statuses and errors against expected values. A target
conforms when every scenario passes::

    from uaps.conformance import run_conformance
    report = run_conformance("langgraph")
    assert report.passed, report.failures()

or ``uaps conformance --target langgraph``.
"""
from __future__ import annotations

import traceback
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any, Callable

from ..adapters import Adapter, get_adapter
from ..loader import ProjectBundle, load_project
from ..runtime.context import ApprovalDecision, ScriptedApprovals
from ..runtime.memory import InMemoryStore
from ..runtime.testing import Call, Final, Script, Transfer


def project_path() -> Path:
    return Path(str(resources.files("uaps.conformance").joinpath("project")))


@dataclass
class Scenario:
    name: str
    description: str
    target: str
    input: Any
    script: Callable[[], Script] = lambda: Script({})
    approvals: Callable[[], ScriptedApprovals] = lambda: ScriptedApprovals()
    output: Any = None
    tool_calls: list[str] | None = None
    tool_calls_unordered: bool = False
    approvals_asked: list[str] | None = None
    statuses: dict[str, str] | None = None
    error: str | None = None  # substring of the exception type name and message
    handoff: str | None = None
    check: Callable[[Any], str | None] | None = None  # extra check on the RunResult; returns an error message
    remote: bool = False  # give the run a fake A2A client that answers {"answer": "remote: <question or message>"}


def _final(answer: str) -> Final:
    return Final({"answer": answer})


SCENARIOS: list[Scenario] = [
    Scenario("agent-final-answer", "A single turn returns structured output", "agent:solo", {"message": "hi"},
             script=lambda: Script({"solo": [_final("hello")]}), output={"answer": "hello"}, tool_calls=[]),
    Scenario("agent-tool-call", "A tool call runs real code and its result reaches the model", "agent:solo", {"message": "hi"},
             script=lambda: Script({"solo": _echo_then_answer}),
             output={"answer": "ping"}, tool_calls=["tool:echo"]),
    Scenario("agent-tool-error", "A failing tool returns its error to the model instead of crashing", "agent:solo", {"message": "hi"},
             script=lambda: Script({"solo": [Call("tool:fail", {"text": "x"}), _final("recovered")]}),
             output={"answer": "recovered"}, tool_calls=["tool:fail"],
             check=lambda r: None if r.trace.of("tool.error") and r.trace.of("tool.error")[0].data["code"] == "BOOM" else "no BOOM tool.error recorded"),
    Scenario("agent-invalid-tool-input", "Tool input is validated against the tool's schema", "agent:solo", {"message": "hi"},
             script=lambda: Script({"solo": [Call("tool:echo", {"wrong": 1}), _final("done")]}), output={"answer": "done"},
             check=lambda r: None if r.trace.of("tool.error") and r.trace.of("tool.error")[0].data["code"] == "INVALID_INPUT" else "no INVALID_INPUT error"),
    Scenario("approval-always-denied", "An external tool asks every time; a denial stops the call", "agent:solo", {"message": "hi"},
             script=lambda: Script({"solo": [Call("tool:danger", {"text": "x"}), _final("not done")]}),
             approvals=lambda: ScriptedApprovals({"tool:danger": False}), output={"answer": "not done"},
             approvals_asked=["tool:danger"], check=lambda r: None if not r.trace.of("tool.result") else "the denied tool ran"),
    Scenario("approval-always-approved", "An approved external tool runs", "agent:solo", {"message": "hi"},
             script=lambda: Script({"solo": [Call("tool:danger", {"text": "x"}), Call("tool:danger", {"text": "y"}), _final("done")]}),
             approvals=lambda: ScriptedApprovals({"tool:danger": True}), output={"answer": "done"},
             approvals_asked=["tool:danger", "tool:danger"], tool_calls=["tool:danger", "tool:danger"]),
    Scenario("approval-first-use", "A first-use binding asks once per run", "agent:solo", {"message": "hi"},
             script=lambda: Script({"solo": [Call("tool:lookup", {"text": "a"}), Call("tool:lookup", {"text": "b"}), _final("done")]}),
             approvals=lambda: ScriptedApprovals(default=True), approvals_asked=["tool:lookup"], tool_calls=["tool:lookup", "tool:lookup"]),
    Scenario("limit-max-tool-calls", "The fifth call over maxToolCalls=4 stops the run", "agent:solo", {"message": "hi"},
             script=lambda: Script({"solo": [Call("tool:echo", {"text": str(i)}) for i in range(5)] + [_final("x")]}),
             error="LimitExceeded"),
    Scenario("usage-recorded", "Each model call's token usage reaches the trace", "agent:frugal", {"message": "hi"},
             script=lambda: Script({"frugal": [Call("tool:echo", {"text": "a"}), _final("ok")]}, usage=(100, 20)),
             output={"answer": "ok"},
             check=lambda r: None if (r.trace.usage.input_tokens, r.trace.usage.output_tokens) == (200, 40)
             else f"usage was {r.trace.usage.input_tokens}/{r.trace.usage.output_tokens}, expected 200/40"),
    Scenario("limit-max-tokens", "The model call that passes maxTokensPerRun=1000 stops the run", "agent:frugal", {"message": "hi"},
             script=lambda: Script({"frugal": [Call("tool:echo", {"text": "a"}), Call("tool:echo", {"text": "b"}), _final("x")]}, usage=(400, 100)),
             error="maxTokensPerRun"),
    Scenario("memory-remember-recall", "Long-term memory saves a fact and recalls it", "agent:keeper", {"message": "hi"},
             script=lambda: Script({"keeper": _memory_policy}), output={"answer": "The user's favourite colour is teal."},
             tool_calls=["memory:remember", "memory:recall"]),
    Scenario("a2a-handoff", "A handoff to a remote A2A agent makes its answer the final answer", "agent:delegator", {"message": "hi"},
             script=lambda: Script({"delegator": [Call("a2a:https://remote.example/.well-known/agent-card.json", {"message": "ping"})]}),
             output={"answer": "remote: ping"}, remote=True),
    Scenario("workflow-remote-agent", "A remote-agent step calls an A2A agent with the step's input", "workflow:remote", {"question": "why"},
             output={"answer": "remote: why"}, remote=True),
    Scenario("input-defaults", "Input defaults from the input schema are applied", "agent:solo", {"message": "hi"},
             script=lambda: Script({"solo": lambda run: _final(run.input["style"])}),
             output={"answer": "plain"}),
    Scenario("input-invalid", "Input that breaks the input schema is rejected before the model runs", "agent:solo", {"nope": 1},
             error="input schema"),
    Scenario("output-invalid", "Output that breaks the output schema is an error", "agent:solo", {"message": "hi"},
             script=lambda: Script({"solo": [Final({"wrong": 1})]}), error="output schema"),
    Scenario("skill-loader", "load_skill returns the SKILL.md body", "agent:solo", {"message": "hi"},
             script=lambda: Script({"solo": _skill_policy}),
             output={"answer": "lower"}),
    Scenario("handoff", "A handoff makes the other agent's answer the final answer", "agent:solo", {"message": "hi"},
             script=lambda: Script({"solo": [Transfer("helper", "please finish")], "helper": [_final("finished by helper")]}),
             output={"answer": "finished by helper"}, handoff="helper"),
    Scenario("guardrail-redact", "An output guardrail redacts personal data", "agent:guarded", {"q": "x"},
             script=lambda: Script({"guarded": [_final("write to jo@example.com")]}), output={"answer": "write to [redacted email]"}),
    Scenario("guardrail-block", "An input guardrail blocks secrets", "agent:guarded", {"q": "key sk-abcdefghijklmnopqrstuv"},
             script=lambda: Script({"guarded": [_final("x")]}), error="GuardrailBlocked"),
    Scenario("workflow-sequential", "Steps run in order and state writes flow downstream", "workflow:seq", {"message": "m"},
             script=lambda: Script({"solo": [_final("first")], "helper": [_final("second")]}),
             output={"first": "first", "second": "second"}, statuses={"one": "succeeded", "two": "succeeded"}),
    Scenario("workflow-parallel-join", "Parallel branches both finish before the join", "workflow:par", {"message": "go"},
             output={"joined": "LEFT GO+right"}, tool_calls=["tool:echo", "tool:lookup", "tool:echo", "tool:echo"], tool_calls_unordered=True),
    Scenario("workflow-conditional-skip", "A false when skips the step; dependents still run", "workflow:cond", {"go": False},
             output={"maybe": "skipped", "after": "skipped"}, statuses={"maybe": "skipped", "after": "succeeded"}),
    Scenario("workflow-conditional-run", "A true when runs the step", "workflow:cond", {"go": True},
             output={"maybe": "succeeded", "after": "ran"}),
    Scenario("workflow-loop", "loop repeats until its condition is true", "workflow:loop", {},
             output={"last": "round 3"}, tool_calls=["tool:echo"] * 3),
    Scenario("workflow-human-approve", "An approved human step lets the workflow continue", "workflow:human-fail", {},
             approvals=lambda: ScriptedApprovals({"ok": True}), output={"shipped": "shipped", "approval": True}, approvals_asked=["ok"]),
    Scenario("workflow-human-reject-fail", "A rejected human step with onReject fail stops the workflow", "workflow:human-fail", {},
             approvals=lambda: ScriptedApprovals({"ok": False}), error="rejected", approvals_asked=["ok"]),
    Scenario("workflow-human-reject-skip", "onReject skip-dependents skips every downstream step", "workflow:human-skip", {},
             approvals=lambda: ScriptedApprovals({"ok": False}), output={"next": "skipped", "last": "skipped", "other": "other"},
             statuses={"ok": "rejected", "next": "skipped", "last": "skipped", "other": "succeeded"}),
    Scenario("workflow-human-input", "A human input step's value is its output", "workflow:human-input", {},
             approvals=lambda: ScriptedApprovals({"ask": ApprovalDecision(True, value="teal")}), output={"text": "colour teal"}),
    Scenario("workflow-error-continue", "onError continue marks the step failed and goes on", "workflow:errors", {},
             output={"after": "flaky was failed"}, statuses={"flaky": "failed", "after": "succeeded"}),
    Scenario("workflow-subworkflow", "A workflow step runs another workflow", "workflow:sub", {},
             output={"text": "inner said round 3"}),
    Scenario("deny-by-default", "With no approval handler, human steps are rejected", "workflow:human-fail", {}, approvals=lambda: None,
             error="rejected"),
]


def _echo_then_answer(run: Any) -> Any:
    if run.turn == 0:
        return Call("tool:echo", {"text": "ping"})
    res = run.tool_results()
    return _final(res[0]["result"]["text"] if res else "no result")


async def _fake_remote(card: str, skill: str | None, args: Any) -> Any:
    text = args.get("question") or args.get("message") if isinstance(args, dict) else args
    return {"answer": f"remote: {text}"}


def _memory_policy(run: Any) -> Any:
    if run.turn == 0:
        return Call("memory:remember", {"text": "The user's favourite colour is teal."})
    if run.turn == 1:
        return Call("memory:recall", {"query": "favourite colour"})
    res = run.tool_results()
    found = res[-1]["result"] if res else []
    return _final(found[0]["text"] if found else "nothing recalled")


def _skill_policy(run: Any) -> Any:
    if run.turn == 0:
        return Call("skill:load", {"name": "house-style"})
    res = run.tool_results()
    return _final("lower" if res and "lower case" in str(res[0]["result"]) else "missing")


@dataclass
class ScenarioResult:
    scenario: Scenario
    passed: bool
    problems: list[str] = field(default_factory=list)


@dataclass
class ConformanceReport:
    target: str
    results: list[ScenarioResult]

    @property
    def passed(self) -> bool:
        return all(r.passed for r in self.results)

    def failures(self) -> dict[str, list[str]]:
        return {r.scenario.name: r.problems for r in self.results if not r.passed}


def run_scenario(adapter: Adapter, bundle: ProjectBundle, sc: Scenario) -> ScenarioResult:
    from ..runtime.context import deny_all

    approvals = sc.approvals()
    handler = approvals if approvals is not None else deny_all
    problems: list[str] = []
    try:
        extra: dict[str, Any] = {"remote_agent": _fake_remote} if sc.remote else {}
        res = adapter.run(bundle, sc.target, sc.input, script=sc.script(), approvals=handler, memory_store=InMemoryStore(), **extra)
    except Exception as e:  # noqa: BLE001 - scenarios compare errors
        text = f"{type(e).__name__}: {e}"
        if sc.error is None:
            problems.append(f"unexpected error {text}\n{traceback.format_exc(limit=3)}")
        elif sc.error.lower() not in text.lower():
            problems.append(f"expected an error containing {sc.error!r}, got {text}")
        if sc.approvals_asked is not None and approvals is not None and [r.name for r in approvals.requests] != sc.approvals_asked:
            problems.append(f"approvals asked {[r.name for r in approvals.requests]}, expected {sc.approvals_asked}")
        return ScenarioResult(sc, not problems, problems)
    if sc.error is not None:
        problems.append(f"expected an error containing {sc.error!r}, but the run succeeded with {res.output!r}")
    if sc.output is not None and res.output != sc.output:
        problems.append(f"output {res.output!r}, expected {sc.output!r}")
    if sc.tool_calls is not None:
        got = res.trace.tool_calls()
        got = [c for c in got if c != "skill:load" and not c.startswith("agent:")]
        if (sorted(got) if sc.tool_calls_unordered else got) != (sorted(sc.tool_calls) if sc.tool_calls_unordered else sc.tool_calls):
            problems.append(f"tool calls {got}, expected {sc.tool_calls}")
    if sc.approvals_asked is not None and approvals is not None:
        asked = [r.name for r in approvals.requests]
        if asked != sc.approvals_asked:
            problems.append(f"approvals asked {asked}, expected {sc.approvals_asked}")
    if sc.statuses is not None:
        got_st = {k: res.steps.get(k, {}).get("status") for k in sc.statuses}
        if got_st != sc.statuses:
            problems.append(f"step statuses {got_st}, expected {sc.statuses}")
    if sc.handoff is not None and [e.name for e in res.trace.of("handoff")] != [sc.handoff]:
        problems.append(f"handoffs {[e.name for e in res.trace.of('handoff')]}, expected [{sc.handoff!r}]")
    if sc.check is not None:
        msg = sc.check(res)
        if msg:
            problems.append(msg)
    return ScenarioResult(sc, not problems, problems)


def run_conformance(target: str | Adapter, scenarios: list[Scenario] | None = None) -> ConformanceReport:
    adapter = get_adapter(target) if isinstance(target, str) else target
    bundle = load_project(project_path())
    return ConformanceReport(adapter.name, [run_scenario(adapter, bundle, sc) for sc in (scenarios or SCENARIOS)])


__all__ = ["ConformanceReport", "SCENARIOS", "Scenario", "ScenarioResult", "project_path", "run_conformance", "run_scenario"]
