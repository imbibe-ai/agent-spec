"""Build targets ("adapters"): one per framework, discovered through entry points.

An adapter declares how it supports each portable feature, checks a project
against that table, writes a build folder, and runs agents and workflows in
its framework. See SPECIFICATION.md section 8 for the contract.
"""
from __future__ import annotations

import asyncio
import importlib.util
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

from ..diagnostics import DiagnosticList
from ..loader import ProjectBundle
from ..runtime.context import ApprovalHandler, deny_all
from ..runtime.engine import AgentExecutor, Engine, RunResult
from ..runtime.testing import Script
from ..runtime.tools import OverrideMap


class Support(str, Enum):
    NATIVE = "native"
    EMULATED = "emulated"
    NOT_ENFORCED = "not-enforced"
    UNSUPPORTED = "unsupported"


#: Portable features a project can use, with what each means.
FEATURES: dict[str, str] = {
    "agent.instructions": "System instructions, role, goal and responsibilities",
    "agent.model": "Model profile by alias with per-environment ids",
    "agent.tools.native": "Native tools (tools/*.yaml, Python functions)",
    "agent.tools.mcp": "MCP tools from servers in the manifest",
    "agent.structured-output": "Output validated against the agent's output schema",
    "agent.handoffs": "Handing the conversation to another agent",
    "agent.skills": "Agent Skills (SKILL.md) with progressive disclosure",
    "agent.guardrails": "Input and output guardrails",
    "agent.memory.long-term": "Long-term memory stores",
    "agent.knowledge": "Retrieval pipelines (knowledge)",
    "agent.a2a-handoff": "Handoffs to remote A2A agents",
    "agent.a2a-expose": "Publishing the agent over A2A",
    "agent.strategy.plan-and-execute": "The plan-and-execute strategy hint",
    "tool.approval": "Human approval before tool calls (effective rules, SPECIFICATION.md §5.2)",
    "tool.http": "Native tools implemented as HTTP calls",
    "limits.max-tool-calls": "permissions.limits.maxToolCalls",
    "limits.timeout": "permissions.limits.timeoutSeconds",
    "limits.max-tokens": "permissions.limits.maxTokensPerRun",
    "permissions.network": "permissions.network.allow",
    "permissions.filesystem": "permissions.filesystem read/write scopes",
    "workflow.sequential": "Steps ordered by needs",
    "workflow.parallel": "Steps whose needs are met run in parallel",
    "workflow.conditional": "Steps with when",
    "workflow.loop": "Steps with loop",
    "workflow.human": "Human approval and input steps",
    "workflow.subworkflow": "Steps that run another workflow",
    "workflow.tool-step": "Steps that call a tool directly",
    "workflow.remote-agent": "Steps that call a remote A2A agent",
    "workflow.error-policy": "onError retry and continue",
}


class BuildError(Exception):
    def __init__(self, diagnostics: DiagnosticList):
        self.diagnostics = diagnostics
        super().__init__("\n".join(d.format() for d in diagnostics.errors))


@dataclass
class BuildResult:
    target: str
    out_dir: Path
    files: list[Path] = field(default_factory=list)
    diagnostics: DiagnosticList = field(default_factory=DiagnosticList)
    report: dict[str, Any] = field(default_factory=dict)


class Adapter(ABC):
    #: Target name used in ``targets:`` and ``--target``.
    name: str = ""
    title: str = ""
    #: pip requirement for the framework, written to the build's requirements.txt.
    requirement: str = ""
    #: Module whose presence means the framework is installed.
    module: str = ""
    #: The extra that installs it: ``pip install agent-spec[<extra>]``.
    extra: str = ""
    support: dict[str, Support] = {}
    #: Why a feature is emulated, not enforced or unsupported on this target.
    notes: dict[str, str] = {}

    def available(self) -> bool:
        try:
            return importlib.util.find_spec(self.module) is not None
        except ModuleNotFoundError:  # a parent package (e.g. google) is missing
            return False

    def support_for(self, feature: str) -> Support:
        return self.support.get(feature, Support.UNSUPPORTED)

    # ------------------------------------------------------------ checks and builds
    def check(self, bundle: ProjectBundle) -> DiagnosticList:
        from .portability import check as portability_check

        return portability_check(self, bundle)

    def build(self, bundle: ProjectBundle, out_dir: Path | None = None) -> BuildResult:
        from .build import write_build

        return write_build(self, bundle, out_dir)

    # ------------------------------------------------------------ running
    @abstractmethod
    def executor(self, bundle: ProjectBundle, *, script: Script | None = None, environment: str | None = None) -> AgentExecutor:
        """An executor that runs one agent in this framework. With ``script``, a scripted fake model replaces the LLM."""

    native_handoffs: bool = False

    def engine(self, bundle: ProjectBundle, *, script: Script | None = None, approvals: ApprovalHandler = deny_all,
               tool_overrides: OverrideMap | None = None, environment: str | None = None, **kw: Any) -> Engine:
        return Engine(bundle, self.executor(bundle, script=script, environment=environment), approvals=approvals,
                      tool_overrides=tool_overrides, environment=environment, native_handoffs=self.native_handoffs, **kw)

    async def arun(self, bundle: ProjectBundle, target: str | None, input: Any, **kw: Any) -> RunResult:
        """Run an agent or workflow. Keyword arguments go to :meth:`engine`."""
        return await self.engine(bundle, **kw).run(target, input)

    def run(self, bundle: ProjectBundle, target: str | None, input: Any, **kw: Any) -> RunResult:
        return asyncio.run(self.arun(bundle, target, input, **kw))
