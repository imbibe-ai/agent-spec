"""Build target: the OpenAI Agents SDK (``openai-agents``).

Agents, function tools, handoffs and structured output map to the SDK's own
types. Workflows run in the UAPS reference runtime, one SDK ``Runner``
per agent step, because the SDK has no declarative workflow graph.
"""
from __future__ import annotations

import itertools
import json
from typing import Any

from ..loader import Loaded, ProjectBundle
from ..models import Agent
from ..refs import Ref
from ..policy import effective_permissions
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
    "agent.structured-output": S.NATIVE, "agent.handoffs": S.NATIVE, "agent.skills": S.EMULATED,
    "agent.guardrails": S.EMULATED, "tool.approval": S.EMULATED, "tool.http": S.EMULATED,
    "limits.max-tool-calls": S.EMULATED, "limits.timeout": S.EMULATED, "limits.max-tokens": S.EMULATED, "agent.memory.long-term": S.EMULATED, "agent.knowledge": S.EMULATED, "workflow.remote-agent": S.EMULATED, "agent.a2a-expose": S.EMULATED, "agent.a2a-handoff": S.EMULATED,
    "permissions.network": S.NOT_ENFORCED, "permissions.filesystem": S.NOT_ENFORCED,
    "agent.strategy.plan-and-execute": S.EMULATED,
    "workflow.sequential": S.EMULATED, "workflow.parallel": S.EMULATED, "workflow.conditional": S.EMULATED,
    "workflow.loop": S.EMULATED, "workflow.human": S.EMULATED, "workflow.subworkflow": S.EMULATED,
    "workflow.tool-step": S.EMULATED, "workflow.error-policy": S.EMULATED,
}
NOTES = {
    "agent.a2a-handoff": "a transfer_to_remote_<host> tool that sends the task to the remote agent with the UAPS A2A client (JSON-RPC, A2A 1.0 or 0.3)",
    "agent.a2a-expose": "uaps serve publishes the agent's Agent Card and answers A2A SendMessage requests",
    "workflow.remote-agent": "the step calls the remote agent with the UAPS A2A client",
    "agent.knowledge": "a search_<pipeline> tool per pipeline, backed by the UAPS retrieval runtime (BM25 or embeddings)",
    "agent.memory.long-term": "remember and recall tools backed by the UAPS memory store (a JSON Lines file per scope under .uaps/memory by default)",
    "agent.tools.mcp": "MCP tools are called through the UAPS MCP client and exposed as FunctionTools, so approvals and limits apply the same way as on other targets",
    "agent.skills": "skill names and descriptions are added to the instructions; a load_skill function tool returns SKILL.md bodies",
    "agent.guardrails": "built-in guardrails run in the UAPS runtime around Runner.run, not as SDK guardrails",
    "tool.approval": "the UAPS tool wrapper asks for approval before the call; the SDK's needs_approval (which pauses the run) is not used",
    "limits.max-tool-calls": "counted by the tool wrapper; max_turns is also set to maxToolCalls + 2",
    "limits.max-tokens": "each model call's usage is recorded in RunHooks.on_llm_end and the run stops once maxTokensPerRun is passed",
    "permissions.network": "HTTP tools from tools/*.yaml are refused unless their host is allowed; Python tools and the SDK itself are not sandboxed",
    "permissions.filesystem": "the SDK has no filesystem sandbox",
    "agent.strategy.plan-and-execute": "treated as tool-loop",
    "workflow.sequential": "workflows run in the UAPS reference runtime; each agent step is one Runner.run",
    "workflow.human": "human steps call the approval handler you pass to run()",
}


class _JsonSchemaOutput:
    """An ``AgentOutputSchemaBase`` built from the agent's JSON Schema (non-strict)."""

    def __init__(self, name: str, schema: dict[str, Any]):
        self._name, self._schema = name, schema

    def is_plain_text(self) -> bool:
        return False

    def name(self) -> str:
        return f"{self._name}_output"

    def json_schema(self) -> dict[str, Any]:
        return self._schema

    def is_strict_json_schema(self) -> bool:
        return False

    def validate_json(self, json_str: str) -> Any:
        return agent_io.parse_output(json_str, self._schema)


def _output_schema_base() -> type:
    from agents.agent_output import AgentOutputSchemaBase

    return type("JsonSchemaOutput", (_JsonSchemaOutput, AgentOutputSchemaBase), {})


_ids = itertools.count(1)


def _scripted_model(script: Script, run: AgentRun, tools: list[PortableTool]) -> Any:
    from agents.items import ModelResponse
    from agents.models.interface import Model
    from agents.usage import Usage
    from openai.types.responses import ResponseFunctionToolCall, ResponseOutputMessage, ResponseOutputText

    names = {t.ref: t.name for t in tools}

    class ScriptedModel(Model):
        async def get_response(self, system_instructions, input, model_settings, tools, output_schema, handoffs, tracing, **kw):
            turn = script.next(run)
            i, o = script.usage or (0, 0)
            usage = Usage(requests=1, input_tokens=i, output_tokens=o, total_tokens=i + o)
            if isinstance(turn, Final):
                item = ResponseOutputMessage(
                    id=f"msg_{next(_ids)}", role="assistant", status="completed", type="message",
                    content=[ResponseOutputText(text=final_text(turn.output), type="output_text", annotations=[])],
                )
                return ModelResponse(output=[item], usage=usage, response_id=None)
            if isinstance(turn, Transfer):
                h = next((h for h in handoffs if h.agent_name == turn.agent), None)
                if h is None:
                    raise RunError(f"{run.agent} has no handoff to {turn.agent}")
                calls = [(h.tool_name, {})]
            else:
                calls = [(names.get(c.tool, c.tool), c.args) for c in Script.calls(turn)]
            items = [ResponseFunctionToolCall(arguments=json.dumps(a), call_id=f"call_{next(_ids)}", name=n, type="function_call", id=f"fc_{next(_ids)}")
                     for n, a in calls]
            return ModelResponse(output=items, usage=usage, response_id=None)

        async def stream_response(self, *a: Any, **kw: Any):  # pragma: no cover - not used
            raise NotImplementedError

    return ScriptedModel()


def _usage_hooks(run: AgentRun) -> Any:
    """Record each model call's tokens as it ends, so maxTokensPerRun stops the run between calls."""
    from agents import RunHooks

    class UsageHooks(RunHooks):
        async def on_llm_end(self, context: Any, agent: Any, response: Any) -> None:
            u = getattr(response, "usage", None)
            if u is not None:
                run.record_usage(u.input_tokens, u.output_tokens)

    return UsageHooks()


class OpenAIAgentsExecutor:
    native_structured_output = True

    def __init__(self, bundle: ProjectBundle, script: Script | None, environment: str | None):
        self.bundle, self.script, self.environment = bundle, script, environment

    def _model(self, agent: Loaded[Agent], run: AgentRun, tools: list[PortableTool]) -> tuple[Any, Any]:
        from agents import ModelSettings

        if self.script is not None:
            return _scripted_model(self.script, run, tools), ModelSettings()
        cfg = resolve_model(self.bundle, agent.doc.spec.model, self.environment)
        ms = model_settings(cfg)
        settings = ModelSettings(temperature=ms.get("temperature"), top_p=ms.get("top_p"), max_tokens=ms.get("max_output_tokens"))
        key = secret(cfg.api_key)
        if cfg.provider == "openai":
            from agents.models.openai_provider import OpenAIProvider

            return OpenAIProvider(api_key=key, base_url=cfg.endpoint).get_model(cfg.model), settings
        try:
            from agents.extensions.models.litellm_model import LitellmModel
        except ImportError as e:
            raise RunError(f"provider {cfg.provider!r} on openai-agents needs LiteLLM: pip install 'openai-agents[litellm]'") from e

        return LitellmModel(model=litellm_name(cfg), api_key=key, base_url=cfg.endpoint), settings

    def _function_tool(self, tool: PortableTool, run: AgentRun) -> Any:
        from agents import FunctionTool

        async def on_invoke(ctx: Any, args_json: str) -> str:
            return await invoke(tool, args_json, run)

        return FunctionTool(name=tool.name, description=tool.description, params_json_schema=tool.input_schema or {"type": "object", "properties": {}},
                            on_invoke_tool=on_invoke, strict_json_schema=False)

    def _build(self, engine: Engine, agent: Loaded[Agent], tools: list[PortableTool], run: AgentRun, built: dict[str, Any]) -> Any:
        from agents import Agent as SdkAgent

        if agent.name in built:
            return built[agent.name][0]
        model, settings = self._model(agent, run, tools)
        out = _output_schema_base()(agent.name, agent.doc.spec.output) if agent.doc.spec.output else None
        sdk = SdkAgent(
            name=agent.name,
            instructions=agent_io.system_instructions(self.bundle, agent, json_output=False),
            handoff_description=agent.doc.spec.role,
            tools=[self._function_tool(t, run) for t in tools],
            model=model, model_settings=settings, output_type=out,
            **({"tool_use_behavior": {"stop_at_tool_names": [t.name for t in tools if t.return_direct]}} if any(t.return_direct for t in tools) else {}),
        )
        built[agent.name] = (sdk, run)
        handoffs = []
        for h in agent.doc.spec.agent_handoffs():
            target = self.bundle.agents[Ref.parse(h).name]
            child = engine.new_run(target, None)
            handoffs.append(self._build(engine, target, engine.tools_for(target, child), child, built))
        sdk.handoffs = handoffs
        return sdk

    async def run_agent(self, engine: Engine, agent: Loaded[Agent], message: str, tools: list[PortableTool], run: AgentRun) -> Any:
        from agents import RunConfig, Runner

        built: dict[str, Any] = {}
        sdk = self._build(engine, agent, tools, run, built)
        limits = effective_permissions(self.bundle, agent.doc).limits
        max_turns = (limits.max_tool_calls + 2) if limits and limits.max_tool_calls else 25
        result = await Runner.run(sdk, message, max_turns=max_turns, run_config=RunConfig(tracing_disabled=True), hooks=_usage_hooks(run))
        last = result.last_agent.name
        if last != agent.name:
            run.trace.add("handoff", last, agent=agent.name)
            run.handoff_to = last
            run.handoff_output = agent_io.parse_output(result.final_output, self.bundle.agents[last].doc.spec.output)
        return result.final_output


class OpenAIAgentsAdapter(Adapter):
    name = "openai-agents"
    title = "OpenAI Agents SDK"
    requirement = "openai-agents>=0.30"
    module = "agents"
    extra = "openai-agents"
    support = SUPPORT
    notes = NOTES
    native_handoffs = True

    def executor(self, bundle: ProjectBundle, *, script: Script | None = None, environment: str | None = None) -> OpenAIAgentsExecutor:
        return OpenAIAgentsExecutor(bundle, script, environment)
