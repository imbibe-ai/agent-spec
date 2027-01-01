"""Build target: CrewAI (``crewai``).

Each agent runs as a one-task ``Crew`` with a CrewAI ``Agent`` (role, goal,
backstory) and ``BaseTool`` wrappers. Workflows run in the UAPS reference
runtime, one crew per agent step, because CrewAI Flows are Python code, not a
declarative graph the build can generate without losing the step semantics of
SPECIFICATION.md §6.
"""
from __future__ import annotations

import asyncio
import os
import re
from collections import deque
from typing import Any, Optional

from ..loader import Loaded, ProjectBundle
from ..models import Agent
from ..models.workflow import Step
from ..policy import effective_permissions
from ..runtime import agent_io
from ..runtime.context import AgentRun, RunError
from ..runtime.engine import Engine
from ..runtime.env import litellm_name, resolve_model, secret
from ..runtime.testing import Call, Final, Script, Transfer
from ..runtime.tools import PortableTool
from ._common import final_text, invoke_sync, model_settings
from .base import Adapter, Support

os.environ.setdefault("CREWAI_DISABLE_TELEMETRY", "true")
os.environ.setdefault("CREWAI_TRACING_ENABLED", "false")
os.environ.setdefault("OTEL_SDK_DISABLED", "true")

S = Support
SUPPORT = {
    "agent.instructions": S.NATIVE, "agent.model": S.NATIVE, "agent.tools.native": S.NATIVE, "agent.tools.mcp": S.NATIVE,
    "agent.structured-output": S.EMULATED, "agent.handoffs": S.EMULATED, "agent.skills": S.EMULATED,
    "agent.guardrails": S.EMULATED, "tool.approval": S.EMULATED, "tool.http": S.EMULATED,
    "limits.max-tool-calls": S.EMULATED, "limits.timeout": S.EMULATED, "limits.max-tokens": S.EMULATED, "agent.memory.long-term": S.EMULATED, "agent.knowledge": S.EMULATED, "workflow.remote-agent": S.EMULATED, "agent.a2a-expose": S.EMULATED, "agent.a2a-handoff": S.EMULATED,
    "permissions.network": S.NOT_ENFORCED, "permissions.filesystem": S.NOT_ENFORCED,
    "agent.strategy.plan-and-execute": S.EMULATED,
    "workflow.sequential": S.NATIVE, "workflow.parallel": S.NATIVE, "workflow.conditional": S.EMULATED,
    "workflow.loop": S.EMULATED, "workflow.human": S.EMULATED, "workflow.subworkflow": S.NATIVE,
    "workflow.tool-step": S.EMULATED, "workflow.error-policy": S.EMULATED,
}
NOTES = {
    "agent.a2a-handoff": "a transfer_to_remote_<host> tool that sends the task to the remote agent with the UAPS A2A client (JSON-RPC, A2A 1.0 or 0.3)",
    "agent.a2a-expose": "uaps serve publishes the agent's Agent Card and answers A2A SendMessage requests",
    "workflow.remote-agent": "the step calls the remote agent with the UAPS A2A client",
    "agent.knowledge": "a search_<pipeline> tool per pipeline, backed by the UAPS retrieval runtime (BM25 or embeddings)",
    "agent.memory.long-term": "remember and recall tools backed by the UAPS memory store (a JSON Lines file per scope under .uaps/memory by default)",
    "agent.instructions": "the role is CrewAI's role, the goal (or role) its goal, and the instructions its backstory",
    "agent.structured-output": "the task asks for JSON matching the output schema and the runtime validates it; output_pydantic is not used because it needs a Python model",
    "agent.handoffs": "emulated as a transfer_to_<agent> tool with result_as_answer; CrewAI delegation (allow_delegation) needs every agent in one crew",
    "agent.tools.mcp": "called through the UAPS MCP client and wrapped as BaseTool",
    "agent.skills": "skill names and descriptions are added to the backstory; a load_skill tool returns SKILL.md bodies (CrewAI's own skills field is not used yet)",
    "agent.guardrails": "built-in guardrails run in the UAPS runtime, not as task guardrails",
    "tool.approval": "the UAPS tool wrapper asks for approval before the call",
    "limits.max-tool-calls": "counted by the tool wrapper; max_iter is also set",
    "limits.max-tokens": "CrewAI reports usage for the whole kickoff, so the limit is checked when the agent finishes: a run over maxTokensPerRun fails, but the tokens are already spent",
    "permissions.network": "HTTP tools from tools/*.yaml are refused unless their host is allowed; Python tools and CrewAI itself are not sandboxed",
    "permissions.filesystem": "CrewAI has no filesystem sandbox",
    "agent.strategy.plan-and-execute": "treated as tool-loop; CrewAI planning is not turned on",
    "workflow.sequential": "compiled to a CrewAI Flow: @start for steps without needs, @listen(and_(...)) for the rest; each agent step is one single-task crew",
    "workflow.subworkflow": "the step runs the other workflow as its own Flow",
    "workflow.conditional": "evaluated inside the step's Flow method; a skipped step still completes, so listeners behave the same",
    "workflow.loop": "repeated inside the step's Flow method",
    "workflow.error-policy": "retry and continue are handled inside the step's Flow method; a failed step stops the Flow's remaining steps",
    "workflow.human": "human steps call the approval handler you pass to run()",
}

_JSON_TYPES: dict[str, Any] = {"string": str, "integer": int, "number": float, "boolean": bool, "array": list, "object": dict}


def _args_model(tool: PortableTool) -> Any:
    from pydantic import ConfigDict, Field, create_model

    schema = tool.input_schema or {}
    props = schema.get("properties", {}) or {}
    required = set(schema.get("required", []) or [])
    fields: dict[str, Any] = {}
    for name, p in props.items():
        t = _JSON_TYPES.get(p.get("type") if isinstance(p, dict) else None, Any)
        desc = p.get("description", "") if isinstance(p, dict) else ""
        # Every field is optional here so the UAPS tool layer, not CrewAI, validates input and reports INVALID_INPUT
        # the same way on every target; the description still says which fields are required.
        fields[name] = (Optional[t], Field(None, description=(desc + " (required)").strip() if name in required else desc))
    return create_model(f"{tool.name}_args", __config__=ConfigDict(extra="allow"), **fields)


def _tool(tool: PortableTool, run: AgentRun, loop: asyncio.AbstractEventLoop) -> Any:
    from crewai.tools import BaseTool

    class SpecTool(BaseTool):
        name: str = tool.name
        description: str = tool.description
        args_schema: Any = _args_model(tool)
        result_as_answer: bool = tool.return_direct

        def _run(self, **kwargs: Any) -> str:
            return invoke_sync(tool, {k: v for k, v in kwargs.items() if v is not None}, run, loop)

    return SpecTool()


def _scripted_llm(script: Script, run: AgentRun, tools: list[PortableTool]) -> Any:
    import json

    from crewai.llms.base_llm import BaseLLM

    names = {t.ref: t.name for t in tools}
    pending: deque[Call] = deque()

    class ScriptedLLM(BaseLLM):
        def call(self, messages: Any, tools: Any = None, callbacks: Any = None, available_functions: Any = None,
                 from_task: Any = None, from_agent: Any = None, response_model: Any = None) -> str:
            if script.usage:
                run.record_usage(*script.usage)
            if not pending:
                turn = script.next(run)
                if isinstance(turn, Final):
                    return f"Thought: I now know the final answer\nFinal Answer: {final_text(turn.output)}"
                if isinstance(turn, Transfer):
                    return (f"Thought: {turn.agent} should answer\nAction: transfer_to_{turn.agent.replace('-', '_')}\n"
                            f"Action Input: {json.dumps({'message': turn.message})}")
                pending.extend(Script.calls(turn))
            c = pending.popleft()
            return f"Thought: I need {c.tool}\nAction: {names.get(c.tool, c.tool)}\nAction Input: {json.dumps(c.args)}"

        async def acall(self, *a: Any, **kw: Any) -> str:
            return self.call(*a, **kw)

        def supports_function_calling(self) -> bool:
            return False

        def supports_stop_words(self) -> bool:
            return False

        def get_context_window_size(self) -> int:
            return 100_000

    return ScriptedLLM(model="uaps-scripted")


class CrewAIExecutor:
    native_structured_output = False

    def __init__(self, bundle: ProjectBundle, script: Script | None, environment: str | None):
        self.bundle, self.script, self.environment = bundle, script, environment

    def _model(self, agent: Loaded[Agent], run: AgentRun, tools: list[PortableTool]) -> Any:
        if self.script is not None:
            return _scripted_llm(self.script, run, tools)
        from crewai import LLM

        cfg = resolve_model(self.bundle, agent.doc.spec.model, self.environment)
        ms = model_settings(cfg)
        return LLM(model=litellm_name(cfg), api_key=secret(cfg.api_key), base_url=cfg.endpoint,
                   temperature=ms.get("temperature"), top_p=ms.get("top_p"), max_tokens=ms.get("max_output_tokens"), seed=ms.get("seed"))

    async def run_agent(self, engine: Engine, agent: Loaded[Agent], message: str, tools: list[PortableTool], run: AgentRun) -> Any:
        from crewai import Agent as CrewAgent, Crew, Process, Task

        loop = asyncio.get_running_loop()
        spec = agent.doc.spec
        limits = effective_permissions(self.bundle, agent.doc).limits
        crew_agent = CrewAgent(
            role=spec.role, goal=spec.goal or spec.role,
            backstory=agent_io.system_instructions(self.bundle, agent, json_output=True),
            llm=self._model(agent, run, tools), tools=[_tool(t, run, loop) for t in tools],
            allow_delegation=False, verbose=False,
            max_iter=(limits.max_tool_calls + 2) if limits and limits.max_tool_calls else 25,
        )
        expected = "One JSON object matching the output schema in your instructions." if spec.output else "The answer."
        task = Task(description=message.replace("{", "{{").replace("}", "}}"), expected_output=expected, agent=crew_agent)
        crew = Crew(agents=[crew_agent], tasks=[task], process=Process.sequential, verbose=False)
        out = await asyncio.to_thread(crew.kickoff)
        tu = getattr(out, "token_usage", None)
        if tu is not None and self.script is None:  # CrewAI reports real usage for the whole kickoff
            run.record_usage(getattr(tu, "prompt_tokens", 0) or 0, getattr(tu, "completion_tokens", 0) or 0)
        return out.raw


class CrewAIEngine(Engine):
    """Runs workflows as native CrewAI Flows: one method per step, @start for roots, @listen(and_(...)) for needs."""

    async def run_workflow(self, name: str, input: Any) -> tuple[Any, dict[str, Any], dict[str, Any]]:
        from crewai.flow.flow import Flow, and_, listen, start

        lw = self.bundle.workflows.get(name)
        if lw is None:
            raise RunError(f"workflow {name!r} not found")
        spec = lw.doc.spec
        wf_ctx = self.new_context(input)
        self.trace.add("workflow.start", name, input=input)
        errors: list[BaseException] = []
        method = {s.id: "s_" + re.sub(r"\W", "_", s.id) for s in spec.steps}
        engine = self

        def make(step: Step) -> Any:
            async def run_step(self: Any, *args: Any) -> str:
                if errors:  # an earlier step failed; Flows keep going, UAPS stops
                    return step.id
                try:
                    await engine.graph_step(lw, step, wf_ctx)
                except BaseException as e:
                    errors.append(e)
                    raise
                return step.id

            run_step.__name__ = method[step.id]
            if not step.needs:
                return start()(run_step)
            needs = [method[n] for n in step.needs]
            return listen(needs[0] if len(needs) == 1 else and_(*needs))(run_step)

        flow_cls = type("UapsFlow_" + re.sub(r"\W", "_", name), (Flow,), {method[s.id]: make(s) for s in spec.steps})
        flow = flow_cls(suppress_flow_events=True)

        async def drive() -> None:
            try:
                await flow.kickoff_async()
            except BaseException:
                if not errors:
                    raise
            if errors:
                raise errors[0]

        t = spec.timeout_seconds
        try:
            await (asyncio.wait_for(drive(), t) if t else drive())
        except asyncio.TimeoutError as e:
            raise RunError(f"workflow {name!r} did not finish within {t}s") from e
        return self.finish_graph_workflow(lw, wf_ctx)


class CrewAIAdapter(Adapter):
    name = "crewai"
    title = "CrewAI"
    requirement = "crewai>=1.0"
    module = "crewai"
    extra = "crewai"
    support = SUPPORT
    notes = NOTES

    def executor(self, bundle: ProjectBundle, *, script: Script | None = None, environment: str | None = None) -> CrewAIExecutor:
        return CrewAIExecutor(bundle, script, environment)

    def engine(self, bundle: ProjectBundle, *, script: Script | None = None, approvals: Any = None, tool_overrides: Any = None,
               environment: str | None = None, **kw: Any) -> Engine:
        from ..runtime.context import deny_all

        return CrewAIEngine(bundle, self.executor(bundle, script=script, environment=environment), approvals=approvals or deny_all,
                            tool_overrides=tool_overrides, environment=environment, native_handoffs=self.native_handoffs, **kw)
