"""The reference target: the runtime with a scripted model and no framework.

It defines the expected behaviour in the conformance suite and lets eval
suites run offline. It cannot call a real LLM.
"""
from __future__ import annotations

from typing import Any

from ..loader import Loaded, ProjectBundle
from ..models import Agent
from ..runtime.context import AgentRun, RunError
from ..runtime.engine import Engine
from ..runtime.testing import Final, Script, Transfer
from ..runtime.tools import PortableTool, result_text
from ._common import invoke
from .base import Adapter, Support

ALL_EMULATED = {
    "agent.instructions": Support.NATIVE, "agent.model": Support.EMULATED, "agent.tools.native": Support.NATIVE,
    "agent.tools.mcp": Support.NATIVE, "agent.structured-output": Support.NATIVE, "agent.handoffs": Support.EMULATED,
    "agent.skills": Support.EMULATED, "agent.guardrails": Support.EMULATED, "tool.approval": Support.EMULATED,
    "tool.http": Support.EMULATED, "limits.max-tool-calls": Support.EMULATED, "limits.timeout": Support.EMULATED,
    "limits.max-tokens": Support.EMULATED, "agent.memory.long-term": Support.EMULATED, "agent.knowledge": Support.EMULATED, "agent.a2a-handoff": Support.EMULATED, "agent.a2a-expose": Support.EMULATED,
    "workflow.remote-agent": Support.NATIVE, "permissions.network": Support.NOT_ENFORCED,
    "permissions.filesystem": Support.NOT_ENFORCED, "agent.strategy.plan-and-execute": Support.EMULATED,
    "workflow.sequential": Support.NATIVE, "workflow.parallel": Support.NATIVE, "workflow.conditional": Support.NATIVE,
    "workflow.loop": Support.NATIVE, "workflow.human": Support.NATIVE, "workflow.subworkflow": Support.NATIVE,
    "workflow.tool-step": Support.NATIVE, "workflow.error-policy": Support.NATIVE,
}


class ScriptedExecutor:
    native_structured_output = True

    def __init__(self, script: Script | None):
        self.script = script

    async def run_agent(self, engine: Engine, agent: Loaded[Agent], message: str, tools: list[PortableTool], run: AgentRun) -> Any:
        if self.script is None:
            raise RunError("the reference target needs a Script; it cannot call a real model")
        by_ref = {t.ref: t for t in tools}
        for _ in range(100):
            turn = self.script.next(run)
            if self.script.usage:
                run.record_usage(*self.script.usage)
            if isinstance(turn, Final):
                return turn.output
            if isinstance(turn, Transfer):
                tool = by_ref.get(f"agent:{turn.agent}")
                if tool is None:
                    raise RunError(f"{agent.name} cannot hand off to {turn.agent}")
                return await tool.call({"message": turn.message}, run)
            for call in Script.calls(turn):
                tool = by_ref.get(call.tool)
                if tool is None:
                    raise RunError(f"{agent.name} has no tool {call.tool}")
                if tool.return_direct:  # a handoff: its result is the final answer
                    return await tool.call(call.args, run)
                await invoke(tool, call.args, run)
        raise RunError(f"agent {agent.name!r} did not finish in 100 turns")


class ReferenceAdapter(Adapter):
    name = "reference"
    title = "Reference (scripted)"
    requirement = ""
    module = "uaps"
    support = ALL_EMULATED
    notes = {"agent.model": "scripted model only; used by the conformance suite and offline evals"}

    def executor(self, bundle: ProjectBundle, *, script: Script | None = None, environment: str | None = None) -> ScriptedExecutor:
        return ScriptedExecutor(script)


__all__ = ["ReferenceAdapter", "ScriptedExecutor", "result_text"]
