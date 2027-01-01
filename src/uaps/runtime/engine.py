"""The reference runtime: runs agents and workflows with the semantics of SPECIFICATION.md section 6.

Targets plug in an :class:`AgentExecutor`, which runs one agent in that
framework. Everything around the agent (input and output contracts,
guardrails, approvals, limits, workflow steps, state and expressions) runs
here, so every target behaves the same. The LangGraph target also reuses
:meth:`Engine.execute_step` inside a native StateGraph.
"""
from __future__ import annotations

import asyncio
import urllib.parse
import uuid
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Protocol

from .. import expressions as ex
from ..graph import descendants, levels
from ..loader import Loaded, ProjectBundle
from ..models import Agent, Workflow
from ..models.workflow import Step
from ..policy import stricter
from ..refs import Ref, try_parse
from ..policy import effective_permissions
from . import agent_io, guardrails, memory, retrieval
from .env import resolve_model
from .context import (
    AgentRun, ApprovalDecision, ApprovalHandler, ApprovalRequest, RunError, RunTrace, UnsupportedFeature, deny_all,
)
from .mcp import McpPool, servers_needed
from .tools import OverrideMap, PortableTool, ToolCallError, agent_tools, load_python_callable, _as_async, _http_impl, safe_name


class StepFailed(RunError):
    pass


class AgentExecutor(Protocol):
    """Runs one agent in a target framework and returns its final answer (text or structured)."""

    native_structured_output: bool

    async def run_agent(self, engine: "Engine", agent: Loaded[Agent], message: str, tools: list[PortableTool], run: AgentRun) -> Any: ...


@dataclass
class RunResult:
    output: Any
    trace: RunTrace
    steps: dict[str, dict[str, Any]] = field(default_factory=dict)
    state: dict[str, Any] = field(default_factory=dict)


HumanHandler = Callable[[Step, dict[str, Any]], Awaitable[ApprovalDecision]]
RemoteAgentClient = Callable[[str, str | None, dict[str, Any]], Awaitable[Any]]


class Engine:
    def __init__(
        self,
        bundle: ProjectBundle,
        executor: AgentExecutor,
        *,
        approvals: ApprovalHandler = deny_all,
        tool_overrides: OverrideMap | None = None,
        environment: str | None = None,
        remote_agent: RemoteAgentClient | None = None,
        native_handoffs: bool = False,
        memory_store: Any = None,
        embedder: Any = None,
        user_id: str = "default",
        session_id: str | None = None,
    ):
        self.bundle = bundle
        self.executor = executor
        self.approvals = approvals
        self.overrides = dict(tool_overrides or {})
        self.environment = environment
        if remote_agent is None:
            from ..a2a import A2AClient

            remote_agent = A2AClient()
        self.remote_agent = remote_agent
        self.native_handoffs = native_handoffs
        self._memory_store = memory_store
        self.embedder = embedder
        self.user_id = user_id
        self.session_id = session_id or uuid.uuid4().hex[:12]
        self.trace = RunTrace()
        self.mcp: McpPool | None = None
        self.loop: asyncio.AbstractEventLoop | None = None

    # ------------------------------------------------------------ entry points
    async def run(self, target: str | None, input: Any) -> RunResult:
        """Run ``agent:x`` or ``workflow:y`` (default: the manifest's entrypoint)."""
        target = target or self.bundle.project.spec.entrypoint
        if not target:
            raise RunError("no target given and the manifest has no entrypoint")
        r = Ref.parse(target)
        self.loop = asyncio.get_running_loop()
        needed = servers_needed(self.bundle, self._agents_reachable(r), self.overrides)
        if needed:
            async with McpPool(self.bundle, needed) as pool:
                self.mcp = pool
                return await self._dispatch(r, input)
        return await self._dispatch(r, input)

    async def _dispatch(self, r: Ref, input: Any) -> RunResult:
        if r.kind == "agent":
            if r.name not in self.bundle.agents:
                raise RunError(f"agent {r.name!r} not found")
            out = await self.run_agent(r.name, input)
            return RunResult(out, self.trace)
        if r.kind == "workflow":
            out, steps, state = await self.run_workflow(r.name, input)
            return RunResult(out, self.trace, steps, state)
        if r.kind in ("tool", "mcp"):
            tool = self.step_tool(str(r))
            run = AgentRun(agent="direct", input=input, trace=self.trace, approvals=self.approvals)
            return RunResult(await tool.call(input or {}, run), self.trace)
        raise RunError(f"cannot run {r}; run an agent:, workflow: or tool: reference")

    def _agents_reachable(self, r: Ref) -> list[str]:
        seen: list[str] = []
        todo = [r]
        wf_seen: set[str] = set()
        while todo:
            x = todo.pop()
            if x.kind == "agent" and x.name not in seen and x.name in self.bundle.agents:
                seen.append(x.name)
                todo += [Ref.parse(h) for h in self.bundle.agents[x.name].doc.spec.agent_handoffs()]
            elif x.kind == "workflow" and x.name not in wf_seen and x.name in self.bundle.workflows:
                wf_seen.add(x.name)
                for s in self.bundle.workflows[x.name].doc.spec.steps:
                    if s.target and try_parse(s.target):
                        todo.append(Ref.parse(s.target))
        return seen

    # ------------------------------------------------------------ agents
    def tools_for(self, agent: Loaded[Agent], run: AgentRun) -> list[PortableTool]:
        tools = agent_tools(self.bundle, agent, overrides=self.overrides, mcp=self.mcp)
        if agent.doc.spec.knowledge:
            tools += retrieval.knowledge_tools(self.bundle, agent, embedder=self.embedder, environment=self.environment)
        if memory.enabled(agent):
            tools += memory.memory_tools(agent, self.memory_store, memory.scope_key(agent, self.user_id, self.session_id),
                                         ranker=self._memory_ranker(agent))
        if not self.native_handoffs:
            tools += self.handoff_tools(agent, run)
        tools += self.a2a_handoff_tools(agent, run)
        return tools

    def a2a_handoff_tools(self, agent: Loaded[Agent], run: AgentRun) -> list[PortableTool]:
        """Handoffs to remote A2A agents: the remote agent's answer becomes this agent's final answer."""
        out = []
        for n, card in enumerate(agent.doc.spec.a2a_handoffs(), 1):
            host = (urllib.parse.urlsplit(card).hostname or f"agent{n}").split(".")[0]

            def make(card_url: str = card) -> Callable[[dict[str, Any]], Awaitable[Any]]:
                async def transfer(args: dict[str, Any]) -> Any:
                    payload = args.get("input") if args.get("input") is not None else args.get("message", "")
                    self.trace.add("a2a.call", card_url, agent=agent.name)
                    result = await self.remote_agent(card_url, None, payload)
                    run.handoff_to, run.handoff_output = card_url, result
                    return result
                return transfer

            out.append(PortableTool(
                ref=f"a2a:{card}", name=f"transfer_to_remote_{safe_name('tool:' + host)}",
                description=f"Hand the task to the remote agent described at {card}. Its answer becomes your final answer.",
                input_schema={"type": "object", "properties": {"message": {"type": "string"}, "input": {"type": "object"}}},
                output_schema=None, side_effects="external", approval="never", impl=make(), kind="handoff", return_direct=True,
            ))
        return out

    def _memory_ranker(self, agent: Loaded[Agent]) -> Any:
        """With ``longTerm.store: pipeline:x``, recall ranks memories with that pipeline's index (BM25 or embeddings)."""
        store = agent.doc.spec.memory.long_term.store if agent.doc.spec.memory and agent.doc.spec.memory.long_term else None
        if not store:
            return None
        lp = self.bundle.pipelines.get(Ref.parse(store).name)
        if lp is None:
            raise RunError(f"{store} does not resolve; run uaps validate")
        spec = lp.doc.spec
        embedder = self.embedder
        if spec.index.type == "embedding" and embedder is None and spec.index.model:
            embedder = retrieval.openai_embedder(resolve_model(self.bundle, spec.index.model, self.environment))

        def rank(texts: list[str], query: str) -> list[float]:
            if spec.index.type == "bm25" or embedder is None:
                return retrieval.BM25(texts).scores(query)
            qv, *vs = embedder([query, *texts])
            return [retrieval._cosine(qv, v) for v in vs]

        return rank

    @property
    def memory_store(self) -> Any:
        if self._memory_store is None:
            self._memory_store = memory.FileMemoryStore(self.bundle.root / ".uaps" / "memory")
        return self._memory_store

    def handoff_tools(self, agent: Loaded[Agent], run: AgentRun) -> list[PortableTool]:
        """Emulated handoffs: one ``transfer_to_<agent>`` tool per target; the target's answer becomes the caller's."""
        out = []
        for h in agent.doc.spec.agent_handoffs():
            target = Ref.parse(h).name

            def make(target: str) -> Callable[[dict[str, Any]], Awaitable[Any]]:
                async def transfer(args: dict[str, Any]) -> Any:
                    run.trace.add("handoff", target, agent=run.agent)
                    t_in = args.get("input") if isinstance(args.get("input"), dict) else {"message": args.get("message", "")}
                    result = await self.run_agent(target, t_in, validate_input=False)
                    run.handoff_to, run.handoff_output = target, result
                    return result
                return transfer

            desc = self.bundle.agents[target].doc.spec.role
            out.append(PortableTool(
                ref=f"agent:{target}", name=f"transfer_to_{safe_name('tool:' + target)}",
                description=f"Hand the task to {target}: {desc} Its answer becomes your final answer.",
                input_schema={"type": "object", "properties": {"message": {"type": "string"}, "input": {"type": "object"}}},
                output_schema=None, side_effects="none", approval="never", impl=make(target), kind="handoff", return_direct=True,
            ))
        return out

    def new_run(self, agent: Loaded[Agent], input: Any) -> AgentRun:
        limits = effective_permissions(self.bundle, agent.doc).limits
        return AgentRun(agent=agent.name, input=input, trace=self.trace, approvals=self.approvals,
                        max_tool_calls=limits.max_tool_calls if limits else None,
                        max_tokens=limits.max_tokens_per_run if limits else None)

    async def run_agent(self, name: str, input: Any, *, validate_input: bool = True) -> Any:
        agent = self.bundle.agents.get(name)
        if agent is None:
            raise RunError(f"agent {name!r} not found")
        if validate_input:
            input = agent_io.check_input(agent, input)
        run = self.new_run(agent, input)
        self.trace.add("agent.start", name, input=input, run=run.run_id)
        input = guardrails.apply(self.bundle, agent, "input", input, run)
        tools = self.tools_for(agent, run)
        limits = effective_permissions(self.bundle, agent.doc).limits
        timeout = limits.timeout_seconds if limits and limits.timeout_seconds else None
        coro = self.executor.run_agent(self, agent, agent_io.input_message(input), tools, run)
        try:
            raw = await (asyncio.wait_for(coro, timeout) if timeout else coro)
        except asyncio.TimeoutError as e:
            raise RunError(f"agent {name!r} did not finish within {timeout}s") from e
        except Exception as e:
            if run.aborted is not None and run.aborted is not e:
                raise run.aborted from e  # the framework wrapped our error; surface the original
            raise
        if run.aborted is not None:  # the framework caught the error and let the model carry on
            raise run.aborted
        run.usage.cost_usd = self._cost(agent, run)
        self.trace.usage.add(run.usage)
        if run.handoff_output is not None:
            output = run.handoff_output
        else:
            output = agent_io.parse_output(raw, agent.doc.spec.output)
        output = guardrails.apply(self.bundle, agent, "output", output, run)
        self.trace.add("agent.end", name, output=output, run=run.run_id, handoff=run.handoff_to,
                       usage={"input_tokens": run.usage.input_tokens, "output_tokens": run.usage.output_tokens, "cost_usd": run.usage.cost_usd})
        return output

    def _cost(self, agent: Loaded[Agent], run: AgentRun) -> float:
        """Cost from the model profile's optional ``x-pricing: {inputPerMTok, outputPerMTok}`` (USD per million tokens)."""
        m = agent.doc.spec.model
        cfg = self.bundle.project.spec.models.get(Ref.parse(m).name) if isinstance(m, str) and try_parse(m) else (m if not isinstance(m, str) else None)
        pricing = cfg.extensions.get("x-pricing") if cfg is not None else None
        if not isinstance(pricing, dict):
            return 0.0
        return (run.usage.input_tokens * float(pricing.get("inputPerMTok", 0)) + run.usage.output_tokens * float(pricing.get("outputPerMTok", 0))) / 1_000_000

    # ------------------------------------------------------------ tools as steps
    def step_tool(self, ref: str) -> PortableTool:
        r = Ref.parse(ref)
        if r.kind == "tool":
            t = self.bundle.tools[r.name]
            ts = t.doc.spec
            if ref in self.overrides:
                impl = _as_async(self.overrides[ref])
            elif hasattr(ts.implementation, "python"):
                impl = _as_async(load_python_callable(self.bundle, ts.implementation.python, t.path))  # type: ignore[union-attr]
            else:
                h = ts.implementation.http  # type: ignore[union-attr]
                impl = _http_impl(h.method, h.url, h.auth)
            approval = ts.effective_approval
            if ts.side_effects in ("write", "external"):
                approval = "always"  # no agent: the default requireApprovalFor applies
            return PortableTool(ref, safe_name(ref), ts.description, ts.input, ts.output, ts.side_effects, approval, impl,
                                timeout=ts.timeout_seconds, retries=ts.retries.max if ts.retries else 0)
        srv = self.bundle.project.spec.mcp_server(r.server or "")
        pol = srv.tool_policies.get(r.name) if srv else None
        side = pol.side_effects if pol else "external"
        approval = stricter(pol.approval if pol else None, "always" if side in ("write", "external") else None)
        if ref in self.overrides:
            impl = _as_async(self.overrides[ref])
        elif self.mcp is not None:
            impl = self.mcp.caller(ref)
        else:
            raise RunError(f"{ref} needs an MCP connection")
        return PortableTool(ref, safe_name(ref), r.name, {}, None, side, approval, impl)

    # ------------------------------------------------------------ workflows
    def new_context(self, input: Any) -> dict[str, Any]:
        return {"workflow": {"input": input}, "steps": {}, "state": {}, "loop": {}}

    async def run_workflow(self, name: str, input: Any) -> tuple[Any, dict[str, Any], dict[str, Any]]:
        lw = self.bundle.workflows.get(name)
        if lw is None:
            raise RunError(f"workflow {name!r} not found")
        spec = lw.doc.spec
        ctx = self.new_context(input)
        self.trace.add("workflow.start", name, input=input)

        async def body() -> None:
            skipped: set[str] = set()
            for wave in levels(spec):
                runnable = [s for s in wave if s.id not in skipped]
                for s in wave:
                    if s.id in skipped:
                        ctx["steps"][s.id] = {"output": None, "status": "skipped"}
                results = await asyncio.gather(*(self.execute_step(lw, s, ctx) for s in runnable))
                for s, update in zip(runnable, results):
                    self.apply_update(ctx, update)
                    if update["steps"][s.id]["status"] == "rejected" and s.human and s.human.on_reject == "skip-dependents":
                        skipped |= descendants(spec, s.id)

        t = spec.timeout_seconds
        try:
            await (asyncio.wait_for(body(), t) if t else body())
        except asyncio.TimeoutError as e:
            raise RunError(f"workflow {name!r} did not finish within {t}s") from e
        output = self.workflow_output(lw, ctx)
        self.trace.add("workflow.end", name, output=output)
        return output, ctx["steps"], ctx["state"]

    async def graph_step(self, lw: Loaded[Workflow], step: Step, ctx: dict[str, Any]) -> None:
        """One step for a framework graph (ADK Workflow, CrewAI Flow) that schedules steps by ``needs``.

        Applies skip-dependents after a rejected human step, then runs the step
        and merges its result into the shared ``ctx``.
        """
        by_id = {s.id: s for s in lw.doc.spec.steps}
        for n in step.needs:
            up = ctx["steps"].get(n, {})
            src = by_id.get(n)
            if up.get("cascade") or (up.get("status") == "rejected" and src is not None and src.human and src.human.on_reject == "skip-dependents"):
                ctx["steps"][step.id] = {"output": None, "status": "skipped", "cascade": True}
                return
        self.apply_update(ctx, await self.execute_step(lw, step, ctx))

    def finish_graph_workflow(self, lw: Loaded[Workflow], ctx: dict[str, Any]) -> tuple[Any, dict[str, Any], dict[str, Any]]:
        steps = {k: {kk: vv for kk, vv in v.items() if kk != "cascade"} for k, v in ctx["steps"].items()}
        view = {"workflow": ctx["workflow"], "steps": steps, "state": ctx["state"], "loop": {}}
        output = self.workflow_output(lw, view)
        self.trace.add("workflow.end", lw.name, output=output)
        return output, steps, ctx["state"]

    @staticmethod
    def apply_update(ctx: dict[str, Any], update: dict[str, Any]) -> None:
        ctx["steps"].update(update.get("steps", {}))
        ctx["state"].update(update.get("state", {}))

    @staticmethod
    def workflow_output(lw: Loaded[Workflow], ctx: dict[str, Any]) -> Any:
        out = lw.doc.spec.output
        if out and out.from_:
            return ex.render(dict(out.from_), ctx)
        return dict(ctx["state"])

    async def execute_step(self, lw: Loaded[Workflow], step: Step, ctx: dict[str, Any], *, human: HumanHandler | None = None) -> dict[str, Any]:
        """Run one step against a read-only context. Returns ``{"steps": {id: …}, "state": {…}}`` to merge.

        Implements ``when``, ``with``, ``loop``, ``writes`` and ``onError`` (SPECIFICATION.md §6.1).
        """
        view = {"workflow": ctx["workflow"], "steps": dict(ctx["steps"]), "state": dict(ctx["state"]), "loop": {}}
        if step.when is not None and not ex.truthy(ex.render(step.when, view)):
            self.trace.add("step.end", step.id, status="skipped")
            return {"steps": {step.id: {"output": None, "status": "skipped"}}, "state": {}}
        self.trace.add("step.start", step.id, type=step.type)
        policy = step.on_error or lw.doc.spec.on_error
        strategy = policy.strategy if policy else "fail"
        retries = (policy.max_retries if policy and policy.max_retries is not None else 1) if strategy == "retry" else 0
        attempt = 0
        while True:
            try:
                output, status = await self._run_step_body(lw, step, view, human)
                break
            except (RunError, ToolCallError) as e:
                if attempt < retries:
                    attempt += 1
                    self.trace.add("step.retry", step.id, attempt=attempt, error=str(e))
                    continue
                self.trace.add("step.end", step.id, status="failed", error=str(e))
                if strategy == "continue":
                    return {"steps": {step.id: {"output": None, "status": "failed", "error": str(e)}}, "state": {}}
                raise StepFailed(f"step {step.id!r} failed: {e}") from e
        view["steps"][step.id] = {"output": output, "status": status}
        writes = {k: ex.render(v, view) for k, v in step.writes.items()} if status == "succeeded" else {}
        self.trace.add("step.end", step.id, status=status)
        return {"steps": {step.id: {"output": output, "status": status}}, "state": writes}

    async def _run_step_body(self, lw: Loaded[Workflow], step: Step, view: dict[str, Any], human: HumanHandler | None) -> tuple[Any, str]:
        max_iter = step.loop.max_iterations if step.loop else 1
        output: Any = None
        status = "succeeded"
        for i in range(1, max_iter + 1):
            view["loop"] = {"iteration": i}
            args = ex.render(step.with_, view)
            coro = self._call_target(lw, step, args, view, human)
            output, status = await (asyncio.wait_for(coro, step.timeout_seconds) if step.timeout_seconds else coro)
            if not step.loop:
                break
            view["steps"][step.id] = {"output": output, "status": status}
            if ex.truthy(ex.render(step.loop.until, view)):
                break
        return output, status

    async def _call_target(self, lw: Loaded[Workflow], step: Step, args: dict[str, Any], view: dict[str, Any], human: HumanHandler | None) -> tuple[Any, str]:
        if step.type == "agent":
            return await self.run_agent(Ref.parse(step.agent or "").name, args), "succeeded"
        if step.type == "tool":
            tool = self.step_tool(step.tool or "")
            run = AgentRun(agent=f"workflow:{lw.name}", input=args, trace=self.trace, approvals=self.approvals)
            return await tool.call(args, run), "succeeded"
        if step.type == "workflow":
            out, _, _ = await self.run_workflow(Ref.parse(step.workflow or "").name, args)
            return out, "succeeded"
        if step.type == "remote-agent":
            if self.remote_agent is None or step.remote_agent is None:
                raise UnsupportedFeature("remote-agent steps need an A2A client; none is configured")
            self.trace.add("a2a.call", step.remote_agent.card, step=step.id)
            try:
                return await self.remote_agent(step.remote_agent.card, step.remote_agent.skill, args), "succeeded"
            except RunError:
                raise
            except Exception as e:  # network and protocol errors become step failures, so onError applies
                raise RunError(f"remote agent at {step.remote_agent.card} failed: {type(e).__name__}: {e}") from e
        if step.type == "human":
            h = step.human
            assert h is not None
            payload = {"with": args, "state": view["state"]}
            if human is not None:
                decision = await human(step, payload)
            else:
                decision = self.approvals(ApprovalRequest("step", step.id, h.prompt, payload=payload, step_kind=h.kind, input_schema=h.input_schema))
            self.trace.add("approval", step.id, approved=decision.approved, step=True)
            if h.kind == "input":
                if not decision.approved:
                    raise StepFailed(f"no input was given for step {step.id!r}")
                return decision.value, "succeeded"
            if not decision.approved:
                if h.on_reject == "fail":
                    raise StepFailed(f"a person rejected step {step.id!r}")
                return decision.as_output(h.kind), "rejected"
            return decision.as_output(h.kind), "succeeded"
        raise RunError(f"unknown step type {step.type!r}")  # pragma: no cover
