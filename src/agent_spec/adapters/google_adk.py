"""Build target: Google Agent Development Kit (``google-adk``).

Agents map to ``LlmAgent``; tools to ``BaseTool`` with JSON Schema
declarations; handoffs to ``sub_agents`` and ADK's own ``transfer_to_agent``.
Workflows run in the Agent Spec reference runtime, one ADK ``Runner`` per agent
step. (ADK's workflow agents cannot express human steps, conditions on
expressions or state writes the way SPECIFICATION.md §6 defines them.)
"""
from __future__ import annotations

import itertools
import re
from typing import Any

from ..loader import Loaded, ProjectBundle
from ..models import Agent
from ..refs import Ref
from ..runtime import agent_io
from ..runtime.context import AgentRun, RunError
from ..runtime.engine import Engine
from ..runtime.env import litellm_name, resolve_model, secret
from ..runtime.testing import Final, Script, Transfer
from ..runtime.tools import PortableTool
from ._common import final_text, invoke, model_settings
from .base import Adapter, Support

S = Support
SUPPORT = {
    "agent.instructions": S.NATIVE, "agent.model": S.NATIVE, "agent.tools.native": S.NATIVE, "agent.tools.mcp": S.NATIVE,
    "agent.structured-output": S.EMULATED, "agent.handoffs": S.NATIVE, "agent.skills": S.EMULATED,
    "agent.guardrails": S.EMULATED, "tool.approval": S.EMULATED, "tool.http": S.EMULATED,
    "limits.max-tool-calls": S.EMULATED, "limits.timeout": S.EMULATED, "limits.max-tokens": S.NOT_ENFORCED,
    "permissions.network": S.NOT_ENFORCED, "permissions.filesystem": S.NOT_ENFORCED,
    "agent.strategy.plan-and-execute": S.EMULATED,
    "workflow.sequential": S.EMULATED, "workflow.parallel": S.EMULATED, "workflow.conditional": S.EMULATED,
    "workflow.loop": S.EMULATED, "workflow.human": S.EMULATED, "workflow.subworkflow": S.EMULATED,
    "workflow.tool-step": S.EMULATED, "workflow.error-policy": S.EMULATED,
}
NOTES = {
    "agent.structured-output": "ADK's output_schema turns off tools, so the agent is asked for JSON in its final message and the runtime validates it",
    "agent.tools.mcp": "called through the Agent Spec MCP client (not McpToolset) so approvals and limits apply the same way on every target",
    "agent.handoffs": "sub_agents with ADK's transfer_to_agent; a handoff cycle keeps only the first edge because ADK agents have one parent",
    "agent.skills": "skill names and descriptions are added to the instruction; a load_skill tool returns SKILL.md bodies",
    "agent.guardrails": "built-in guardrails run in the Agent Spec runtime, not as ADK callbacks",
    "tool.approval": "the Agent Spec tool wrapper asks for approval before the call",
    "limits.max-tool-calls": "counted by the tool wrapper; RunConfig.max_llm_calls is also set",
    "limits.max-tokens": "usage is recorded but not enforced",
    "permissions.network": "ADK has no network sandbox",
    "permissions.filesystem": "ADK has no filesystem sandbox",
    "agent.strategy.plan-and-execute": "treated as tool-loop; ADK planners are not configured",
    "workflow.sequential": "workflows run in the Agent Spec reference runtime; each agent step is one ADK Runner",
    "workflow.human": "human steps call the approval handler you pass to run()",
}

_ids = itertools.count(1)


def adk_name(name: str) -> str:
    """ADK agent names must be Python identifiers."""
    return re.sub(r"\W", "_", name)


def _tool(tool: PortableTool, run: AgentRun) -> Any:
    from google.adk.tools.base_tool import BaseTool
    from google.genai import types

    class SpecTool(BaseTool):
        def _get_declaration(self) -> types.FunctionDeclaration:
            return types.FunctionDeclaration(name=tool.name, description=tool.description,
                                             parameters_json_schema=tool.input_schema or {"type": "object", "properties": {}})

        async def run_async(self, *, args: dict[str, Any], tool_context: Any) -> Any:
            return {"result": await invoke(tool, args, run)}

    return SpecTool(name=tool.name, description=tool.description)


def _scripted_llm(script: Script, run: AgentRun, tools: list[PortableTool]) -> Any:
    from google.adk.models.base_llm import BaseLlm
    from google.adk.models.llm_response import LlmResponse
    from google.genai import types

    names = {t.ref: t.name for t in tools}

    class ScriptedLlm(BaseLlm):
        async def generate_content_async(self, llm_request: Any, stream: bool = False):
            turn = script.next(run)
            if isinstance(turn, Final):
                parts = [types.Part(text=final_text(turn.output))]
            elif isinstance(turn, Transfer):
                parts = [types.Part(function_call=types.FunctionCall(id=f"c{next(_ids)}", name="transfer_to_agent", args={"agent_name": adk_name(turn.agent)}))]
            else:
                parts = [types.Part(function_call=types.FunctionCall(id=f"c{next(_ids)}", name=names.get(c.tool, c.tool), args=c.args)) for c in Script.calls(turn)]
            yield LlmResponse(content=types.Content(role="model", parts=parts), turn_complete=True,
                              usage_metadata=types.GenerateContentResponseUsageMetadata(prompt_token_count=0, candidates_token_count=0, total_token_count=0))

    return ScriptedLlm(model="agent-spec-scripted")


class GoogleADKExecutor:
    native_structured_output = False

    def __init__(self, bundle: ProjectBundle, script: Script | None, environment: str | None):
        self.bundle, self.script, self.environment = bundle, script, environment

    def _model(self, agent: Loaded[Agent], run: AgentRun, tools: list[PortableTool]) -> tuple[Any, Any]:
        if self.script is not None:
            return _scripted_llm(self.script, run, tools), None
        from google.genai import types

        cfg = resolve_model(self.bundle, agent.doc.spec.model, self.environment)
        ms = model_settings(cfg)
        gen = types.GenerateContentConfig(temperature=ms.get("temperature"), top_p=ms.get("top_p"), max_output_tokens=ms.get("max_output_tokens"), seed=ms.get("seed"))
        if cfg.provider == "google":
            return cfg.model, gen
        try:
            from google.adk.models.lite_llm import LiteLlm
        except ImportError as e:
            raise RunError(f"provider {cfg.provider!r} on google-adk needs LiteLLM: pip install 'google-adk[extensions]'") from e

        kw: dict[str, Any] = {}
        if secret(cfg.api_key):
            kw["api_key"] = secret(cfg.api_key)
        if cfg.endpoint:
            kw["api_base"] = cfg.endpoint
        return LiteLlm(model=litellm_name(cfg), **kw), gen

    def _build(self, engine: Engine, agent: Loaded[Agent], tools: list[PortableTool], run: AgentRun, built: dict[str, Any]) -> Any:
        from google.adk.agents import LlmAgent

        model, gen = self._model(agent, run, tools)
        text = agent_io.system_instructions(self.bundle, agent, json_output=True)
        kw: dict[str, Any] = {}
        if gen is not None:
            kw["generate_content_config"] = gen
        adk = LlmAgent(name=adk_name(agent.name), description=agent.doc.spec.role, model=model,
                       instruction=lambda ctx, _t=text: _t, tools=[_tool(t, run) for t in tools], **kw)
        built[agent.name] = (adk, run)
        subs = []
        for h in agent.doc.spec.agent_handoffs():
            target = self.bundle.agents[Ref.parse(h).name]
            if target.name in built:
                continue
            child = engine.new_run(target, None)
            subs.append(self._build(engine, target, engine.tools_for(target, child), child, built))
        if subs:
            adk.sub_agents = subs
            for s in subs:
                s.parent_agent = adk
        return adk

    async def run_agent(self, engine: Engine, agent: Loaded[Agent], message: str, tools: list[PortableTool], run: AgentRun) -> Any:
        from google.adk.agents.run_config import RunConfig
        from google.adk.runners import InMemoryRunner
        from google.genai import types

        built: dict[str, Any] = {}
        root = self._build(engine, agent, tools, run, built)
        runner = InMemoryRunner(agent=root, app_name="agentspec")
        session = await runner.session_service.create_session(app_name="agentspec", user_id="agentspec")
        limits = agent.doc.spec.permissions.limits
        cfg = RunConfig(max_llm_calls=(limits.max_tool_calls + 5) if limits and limits.max_tool_calls else 50)
        final, author = None, None
        async for event in runner.run_async(user_id="agentspec", session_id=session.id,
                                            new_message=types.Content(role="user", parts=[types.Part(text=message)]), run_config=cfg):
            um = getattr(event, "usage_metadata", None)
            if um is not None:
                run.usage.input_tokens += um.prompt_token_count or 0
                run.usage.output_tokens += um.candidates_token_count or 0
            if event.is_final_response() and event.content and event.content.parts:
                text = "".join(p.text or "" for p in event.content.parts)
                if text:
                    final, author = text, event.author
            if getattr(event, "error_message", None):
                raise RunError(f"ADK: {event.error_message}")
        if final is None:
            raise RunError(f"agent {agent.name!r} produced no final answer")
        by_adk = {adk_name(n): n for n in built}
        last = by_adk.get(author or "", agent.name)
        if last != agent.name:
            run.trace.add("handoff", last, agent=agent.name)
            run.handoff_to = last
            run.handoff_output = agent_io.parse_output(final, self.bundle.agents[last].doc.spec.output)
        return final


class GoogleADKAdapter(Adapter):
    name = "google-adk"
    title = "Google ADK"
    requirement = "google-adk>=2.0"
    module = "google.adk"
    extra = "google-adk"
    support = SUPPORT
    notes = NOTES
    native_handoffs = True

    def executor(self, bundle: ProjectBundle, *, script: Script | None = None, environment: str | None = None) -> GoogleADKExecutor:
        return GoogleADKExecutor(bundle, script, environment)
