"""Build target: LangGraph (``langgraph`` + ``langchain-core``).

Agents are LangGraph ReAct agents (``create_react_agent``) with LangChain
``StructuredTool`` wrappers. Workflows compile to a native ``StateGraph``:
one node per step, edges from ``needs`` (so parallel branches run in the same
superstep and joins wait for every branch), human steps as ``interrupt()`` with
a checkpointer, and sub-workflows as nested graphs. Each node runs the step
with the shared step semantics of SPECIFICATION.md §6.1.
"""
from __future__ import annotations

import asyncio
import itertools
import operator
import uuid
import warnings
from typing import Annotated, Any, TypedDict

from .. import expressions as ex
from ..loader import Loaded, ProjectBundle
from ..models import Agent
from ..models.workflow import Step
from ..policy import effective_permissions
from ..runtime import agent_io
from ..runtime.context import AgentRun, ApprovalDecision, ApprovalRequest, RunError
from ..runtime.engine import Engine
from ..runtime.env import resolve_model, secret
from ..runtime.testing import Final, Script, Transfer
from ..runtime.tools import PortableTool
from ._common import final_text, invoke, model_settings
from .base import Adapter, Support

S = Support
SUPPORT = {
    "agent.instructions": S.NATIVE, "agent.model": S.NATIVE, "agent.tools.native": S.NATIVE, "agent.tools.mcp": S.NATIVE,
    "agent.structured-output": S.EMULATED, "agent.handoffs": S.EMULATED, "agent.skills": S.EMULATED,
    "agent.guardrails": S.EMULATED, "tool.approval": S.EMULATED, "tool.http": S.EMULATED,
    "limits.max-tool-calls": S.EMULATED, "limits.timeout": S.EMULATED, "limits.max-tokens": S.EMULATED, "agent.memory.long-term": S.EMULATED, "agent.knowledge": S.EMULATED, "workflow.remote-agent": S.EMULATED, "agent.a2a-expose": S.EMULATED, "agent.a2a-handoff": S.EMULATED,
    "permissions.network": S.NOT_ENFORCED, "permissions.filesystem": S.NOT_ENFORCED,
    "agent.strategy.plan-and-execute": S.EMULATED,
    "workflow.sequential": S.NATIVE, "workflow.parallel": S.NATIVE, "workflow.conditional": S.EMULATED,
    "workflow.loop": S.EMULATED, "workflow.human": S.NATIVE, "workflow.subworkflow": S.NATIVE,
    "workflow.tool-step": S.NATIVE, "workflow.error-policy": S.EMULATED,
}
NOTES = {
    "agent.a2a-handoff": "a transfer_to_remote_<host> tool that sends the task to the remote agent with the UAPS A2A client (JSON-RPC, A2A 1.0 or 0.3)",
    "agent.a2a-expose": "uaps serve publishes the agent's Agent Card and answers A2A SendMessage requests",
    "workflow.remote-agent": "the step calls the remote agent with the UAPS A2A client",
    "agent.knowledge": "a search_<pipeline> tool per pipeline, backed by the UAPS retrieval runtime (BM25 or embeddings)",
    "agent.memory.long-term": "remember and recall tools backed by the UAPS memory store (a JSON Lines file per scope under .uaps/memory by default)",
    "agent.structured-output": "the agent is asked for JSON in its final message and the runtime validates it; response_format is not used because it costs a second model call",
    "agent.handoffs": "a transfer_to_<agent> tool with return_direct runs the target agent and returns its answer",
    "agent.tools.mcp": "called through the UAPS MCP client (not langchain-mcp-adapters) and wrapped as StructuredTool",
    "agent.skills": "skill names and descriptions are added to the prompt; a load_skill tool returns SKILL.md bodies",
    "agent.guardrails": "built-in guardrails run in the UAPS runtime around the agent",
    "tool.approval": "the UAPS tool wrapper asks for approval before the call",
    "limits.max-tool-calls": "counted by the tool wrapper; recursion_limit is also set",
    "limits.max-tokens": "each model call's usage_metadata is recorded by a callback and the run stops once maxTokensPerRun is passed",
    "permissions.network": "HTTP tools from tools/*.yaml are refused unless their host is allowed; Python tools and LangGraph itself are not sandboxed",
    "permissions.filesystem": "LangGraph has no filesystem sandbox",
    "agent.strategy.plan-and-execute": "treated as tool-loop",
    "workflow.conditional": "evaluated inside the step's node; a skipped node still runs and records status skipped, so joins behave the same",
    "workflow.loop": "repeated inside the step's node",
    "workflow.error-policy": "retry and continue are handled inside the step's node",
    "workflow.human": "interrupt() with an in-memory checkpointer; run() answers each interrupt with your approval handler and resumes",
}

_ids = itertools.count(1)


def _merge(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    return {**(a or {}), **(b or {})}


class WorkflowState(TypedDict):
    workflow: dict[str, Any]
    steps: Annotated[dict[str, Any], _merge]
    state: Annotated[dict[str, Any], _merge]


def _lc_tool(tool: PortableTool, run: AgentRun) -> Any:
    from langchain_core.tools import StructuredTool

    async def coroutine(**kwargs: Any) -> str:
        return await invoke(tool, kwargs, run)

    def func(**kwargs: Any) -> str:  # pragma: no cover - the graph runs async
        raise RuntimeError("call this tool asynchronously")

    schema = dict(tool.input_schema or {"type": "object", "properties": {}})
    schema.setdefault("properties", {})
    return StructuredTool(name=tool.name, description=tool.description, args_schema=schema, func=func,
                          coroutine=coroutine, return_direct=tool.return_direct)


def _scripted_chat_model(script: Script, run: AgentRun, tools: list[PortableTool]) -> Any:
    from langchain_core.language_models.chat_models import BaseChatModel
    from langchain_core.messages import AIMessage
    from langchain_core.outputs import ChatGeneration, ChatResult

    names = {t.ref: t.name for t in tools}

    class ScriptedChatModel(BaseChatModel):
        @property
        def _llm_type(self) -> str:
            return "uaps-scripted"

        def bind_tools(self, tools: Any, **kw: Any) -> "ScriptedChatModel":
            return self

        def _generate(self, messages: Any, stop: Any = None, run_manager: Any = None, **kw: Any) -> ChatResult:
            turn = script.next(run)
            i, o = script.usage or (0, 0)
            usage = {"input_tokens": i, "output_tokens": o, "total_tokens": i + o}
            if isinstance(turn, Final):
                msg = AIMessage(content=final_text(turn.output), usage_metadata=usage)
            elif isinstance(turn, Transfer):
                msg = AIMessage(content="", usage_metadata=usage,
                                tool_calls=[{"name": f"transfer_to_{turn.agent.replace('-', '_')}", "args": {"message": turn.message}, "id": f"c{next(_ids)}"}])
            else:
                msg = AIMessage(content="", usage_metadata=usage,
                                tool_calls=[{"name": names.get(c.tool, c.tool), "args": c.args, "id": f"c{next(_ids)}"} for c in Script.calls(turn)])
            return ChatResult(generations=[ChatGeneration(message=msg)])

    return ScriptedChatModel()


def _usage_callback(run: AgentRun) -> Any:
    """Record each model call's tokens as it ends, so maxTokensPerRun stops the run between calls."""
    from langchain_core.callbacks import AsyncCallbackHandler

    class UsageCallback(AsyncCallbackHandler):
        raise_error = True  # a LimitExceeded must stop the graph, not be logged and ignored

        async def on_llm_end(self, response: Any, **kw: Any) -> None:
            for gens in response.generations:
                for g in gens:
                    um = getattr(getattr(g, "message", None), "usage_metadata", None) or {}
                    if um:
                        run.record_usage(um.get("input_tokens", 0), um.get("output_tokens", 0))

    return UsageCallback()


_PROVIDERS = {
    "openai": ("langchain_openai", "ChatOpenAI", "langchain-openai"),
    "azure-openai": ("langchain_openai", "AzureChatOpenAI", "langchain-openai"),
    "anthropic": ("langchain_anthropic", "ChatAnthropic", "langchain-anthropic"),
    "google": ("langchain_google_genai", "ChatGoogleGenerativeAI", "langchain-google-genai"),
    "ollama": ("langchain_ollama", "ChatOllama", "langchain-ollama"),
}


class LangGraphExecutor:
    native_structured_output = False

    def __init__(self, bundle: ProjectBundle, script: Script | None, environment: str | None):
        self.bundle, self.script, self.environment = bundle, script, environment

    def _model(self, agent: Loaded[Agent], run: AgentRun, tools: list[PortableTool]) -> Any:
        if self.script is not None:
            return _scripted_chat_model(self.script, run, tools)
        import importlib

        cfg = resolve_model(self.bundle, agent.doc.spec.model, self.environment)
        ms = model_settings(cfg)
        kw: dict[str, Any] = {"model": cfg.model}
        if "temperature" in ms:
            kw["temperature"] = ms["temperature"]
        if secret(cfg.api_key):
            kw["api_key"] = secret(cfg.api_key)
        if cfg.endpoint:
            kw["base_url"] = cfg.endpoint
        if cfg.provider not in _PROVIDERS:
            raise RunError(f"the langgraph target has no chat model for provider {cfg.provider!r}; known: {', '.join(_PROVIDERS)}")
        mod, cls, pkg = _PROVIDERS[cfg.provider]
        try:
            return getattr(importlib.import_module(mod), cls)(**kw)
        except ImportError as e:
            raise RunError(f"provider {cfg.provider!r} needs {pkg}: pip install {pkg}") from e

    async def run_agent(self, engine: Engine, agent: Loaded[Agent], message: str, tools: list[PortableTool], run: AgentRun) -> Any:
        from langchain_core.messages import HumanMessage
        from langgraph.prebuilt import create_react_agent

        with warnings.catch_warnings():  # moved to langchain.agents.create_agent in LangGraph 1.0; langgraph alone still ships it
            warnings.simplefilter("ignore")
            graph = create_react_agent(self._model(agent, run, tools), [_lc_tool(t, run) for t in tools],
                                       prompt=agent_io.system_instructions(self.bundle, agent, json_output=True), name=agent.name.replace("-", "_"))
        limits = effective_permissions(self.bundle, agent.doc).limits
        recursion = 2 * (limits.max_tool_calls or 20) + 5 if limits else 45
        result = await graph.ainvoke({"messages": [HumanMessage(content=message)]},
                                     {"recursion_limit": recursion, "callbacks": [_usage_callback(run)]})
        content = result["messages"][-1].content
        return content if isinstance(content, str) else "".join(p.get("text", "") for p in content if isinstance(p, dict))


class LangGraphEngine(Engine):
    """Runs workflows as native LangGraph StateGraphs."""

    def compile_workflow(self, lw: Any) -> Any:
        from langgraph.checkpoint.memory import InMemorySaver
        from langgraph.graph import END, START, StateGraph

        spec = lw.doc.spec
        g = StateGraph(WorkflowState)
        for step in spec.steps:
            g.add_node(step.id, self._node(lw, step))
        needed_by: set[str] = set()
        for step in spec.steps:
            if step.needs:
                g.add_edge(list(step.needs) if len(step.needs) > 1 else step.needs[0], step.id)
                needed_by |= set(step.needs)
            else:
                g.add_edge(START, step.id)
        for step in spec.steps:
            if step.id not in needed_by:
                g.add_edge(step.id, END)
        return g.compile(checkpointer=InMemorySaver())

    def _node(self, lw: Any, step: Step) -> Any:
        from langgraph.types import interrupt

        by_id = {s.id: s for s in lw.doc.spec.steps}

        async def node(st: WorkflowState) -> dict[str, Any]:
            ctx = {"workflow": st["workflow"], "steps": dict(st["steps"]), "state": dict(st["state"]), "loop": {}}
            for n in step.needs:  # skip-dependents after a rejected human step
                up = ctx["steps"].get(n, {})
                src = by_id.get(n)
                if up.get("cascade") or (up.get("status") == "rejected" and src is not None and src.human and src.human.on_reject == "skip-dependents"):
                    return {"steps": {step.id: {"output": None, "status": "skipped", "cascade": True}}}
            human = None
            if step.type == "human" and step.human and (step.when is None or ex.truthy(ex.render(step.when, ctx))):
                payload = {"with": ex.render(step.with_, ctx), "state": ctx["state"]}
                answer = interrupt({"step": step.id, "prompt": step.human.prompt, "kind": step.human.kind, "payload": payload})
                decision = ApprovalDecision(bool(answer.get("approved")), answer.get("comment"), answer.get("value"))

                async def human(_s: Step, _p: dict[str, Any], _d: ApprovalDecision = decision) -> ApprovalDecision:
                    return _d

            update = await self.execute_step(lw, step, ctx, human=human)
            return {"steps": update["steps"], "state": update["state"]}

        return node

    async def run_workflow(self, name: str, input: Any) -> tuple[Any, dict[str, Any], dict[str, Any]]:
        from langgraph.types import Command

        lw = self.bundle.workflows.get(name)
        if lw is None:
            raise RunError(f"workflow {name!r} not found")
        graph = self.compile_workflow(lw)
        config = {"configurable": {"thread_id": str(uuid.uuid4())}, "recursion_limit": 10 * len(lw.doc.spec.steps) + 10}
        self.trace.add("workflow.start", name, input=input)

        async def drive() -> dict[str, Any]:
            result = await graph.ainvoke({"workflow": {"input": input}, "steps": {}, "state": {}}, config)
            while result.get("__interrupt__"):
                resume: dict[str, Any] = {}
                for intr in result["__interrupt__"]:
                    v = intr.value
                    d = self.approvals(ApprovalRequest("step", v["step"], v["prompt"], payload=v["payload"], step_kind=v["kind"]))
                    resume[intr.id] = {"approved": d.approved, "comment": d.comment, "value": d.value}
                result = await graph.ainvoke(Command(resume=resume), config)
            return result

        t = lw.doc.spec.timeout_seconds
        try:
            final = await (asyncio.wait_for(drive(), t) if t else drive())
        except asyncio.TimeoutError as e:
            raise RunError(f"workflow {name!r} did not finish within {t}s") from e
        steps = {k: {kk: vv for kk, vv in v.items() if kk != "cascade"} for k, v in final["steps"].items()}
        ctx = {"workflow": {"input": input}, "steps": steps, "state": final["state"], "loop": {}}
        output = self.workflow_output(lw, ctx)
        self.trace.add("workflow.end", name, output=output)
        return output, steps, final["state"]


class LangGraphAdapter(Adapter):
    name = "langgraph"
    title = "LangGraph"
    requirement = "langgraph>=1.0"
    module = "langgraph"
    extra = "langgraph"
    support = SUPPORT
    notes = NOTES

    def executor(self, bundle: ProjectBundle, *, script: Script | None = None, environment: str | None = None) -> LangGraphExecutor:
        return LangGraphExecutor(bundle, script, environment)

    def engine(self, bundle: ProjectBundle, *, script: Script | None = None, approvals: Any = None, tool_overrides: Any = None,
               environment: str | None = None, **kw: Any) -> Engine:
        from ..runtime.context import deny_all

        return LangGraphEngine(bundle, self.executor(bundle, script=script, environment=environment), approvals=approvals or deny_all,
                               tool_overrides=tool_overrides, environment=environment, **kw)


_ = operator
