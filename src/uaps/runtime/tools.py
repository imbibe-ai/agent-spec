"""The portable tool layer.

Every target wraps the same :class:`PortableTool` objects in its own tool type,
so input validation, approvals, call limits, error contracts and tracing work
the same everywhere. What differs per target is only the wrapper.
"""
from __future__ import annotations

import asyncio
import importlib.util
import inspect
import json
import re
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

from jsonschema import Draft202012Validator

from ..loader import Loaded, ProjectBundle
from ..models import Agent
from ..policy import resolve_tool, effective_permissions, policy_denial
from ..refs import Ref
from .context import AgentRun, ApprovalDenied, ApprovalRequest, LimitExceeded, RunError
from .env import secret

ToolImpl = Callable[..., Any]


class ToolCallError(RunError):
    def __init__(self, code: str, message: str, retryable: bool = False):
        self.code = code
        self.retryable = retryable
        super().__init__(f"{code}: {message}")


def safe_name(ref: str) -> str:
    """A tool name every framework accepts (``^[A-Za-z0-9_]{1,64}$``)."""
    r = Ref.parse(ref)
    base = f"{r.server}__{r.name}" if r.kind == "mcp" else r.name
    return re.sub(r"[^A-Za-z0-9_]", "_", base)[:64]


@dataclass
class PortableTool:
    ref: str
    name: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any] | None
    side_effects: str
    approval: str  # effective rule for this agent
    impl: Callable[[dict[str, Any]], Awaitable[Any]]
    timeout: float | None = None
    retries: int = 0
    kind: str = "function"  # function | skill-loader | handoff
    return_direct: bool = False
    meta: dict[str, Any] = field(default_factory=dict)

    async def call(self, args: dict[str, Any], run: AgentRun) -> Any:
        """Validate, ask for approval if the rule says so, run, trace. Raises ToolCallError on failure."""
        args = dict(args or {})
        run.trace.add("tool.call", self.ref, agent=run.agent, run=run.run_id, args=args)
        if self.kind == "function":
            run.tool_calls += 1
            if run.max_tool_calls is not None and run.tool_calls > run.max_tool_calls:
                run.trace.add("tool.error", self.ref, agent=run.agent, run=run.run_id, code="LIMIT_EXCEEDED")
                run.aborted = LimitExceeded(f"agent {run.agent!r} exceeded maxToolCalls={run.max_tool_calls}")
                raise run.aborted
        errors = sorted(Draft202012Validator(self.input_schema).iter_errors(args), key=str) if self.input_schema else []
        if errors:
            msg = errors[0].message
            run.trace.add("tool.error", self.ref, agent=run.agent, run=run.run_id, code="INVALID_INPUT", message=msg)
            raise ToolCallError("INVALID_INPUT", msg)
        if self._needs_approval(run):
            decision = run.approvals(ApprovalRequest("tool", self.ref, f"Allow {run.agent} to call {self.ref}?", payload=args, agent=run.agent))
            run.trace.add("approval", self.ref, agent=run.agent, approved=decision.approved)
            if not decision.approved:
                raise ApprovalDenied(f"a person did not approve {self.ref}")
            run.approved_once.add(self.ref)
        attempt = 0
        while True:
            try:
                coro = self.impl(args)
                result = await (asyncio.wait_for(coro, self.timeout) if self.timeout else coro)
                break
            except asyncio.TimeoutError:
                err = ToolCallError("TIMEOUT", f"{self.ref} did not finish within {self.timeout}s", retryable=True)
            except ToolCallError as e:
                err = e
            except Exception as e:  # tool bugs become error results, not crashes
                code = getattr(e, "code", None) or type(e).__name__.upper()
                err = ToolCallError(str(code), str(e), retryable=False)
            if attempt < self.retries and err.retryable:
                attempt += 1
                continue
            run.trace.add("tool.error", self.ref, agent=run.agent, run=run.run_id, code=err.code, message=str(err))
            raise err
        run.trace.add("tool.result", self.ref, agent=run.agent, run=run.run_id, result=result)
        return result

    def _needs_approval(self, run: AgentRun) -> bool:
        if self.approval == "always":
            return True
        if self.approval == "first-use":
            return self.ref not in run.approved_once
        return False


def result_text(result: Any) -> str:
    """How a tool result is shown to a model."""
    return result if isinstance(result, str) else json.dumps(result, default=str)


# ---------------------------------------------------------------- native tools

def load_python_callable(bundle: ProjectBundle, spec: str, tool_file: Path) -> ToolImpl:
    """Import ``path/to/file.py:function``, relative to the project root (or the tool file)."""
    path_s, func = spec.rsplit(":", 1)
    path = bundle.root / path_s
    if not path.is_file():
        path = tool_file.parent / path_s
    mod_name = "uaps_user_" + re.sub(r"\W", "_", str(path.resolve()))
    module = sys.modules.get(mod_name)
    if module is None:
        s = importlib.util.spec_from_file_location(mod_name, path)
        if s is None or s.loader is None:
            raise RunError(f"cannot import {path}")
        module = importlib.util.module_from_spec(s)
        sys.modules[mod_name] = module
        s.loader.exec_module(module)
    fn = getattr(module, func, None)
    if fn is None:
        raise RunError(f"{path} has no function {func!r}")
    return fn


def _as_async(fn: ToolImpl) -> Callable[[dict[str, Any]], Awaitable[Any]]:
    async def call(args: dict[str, Any]) -> Any:
        if inspect.iscoroutinefunction(fn):
            return await fn(**args)
        return await asyncio.to_thread(fn, **args)

    return call


def host_allowed(host: str, allow: list[str]) -> bool:
    """Whether ``host`` matches permissions.network.allow: exact names, or ``*.example.com`` for subdomains."""
    host = (host or "").lower().rstrip(".")
    for a in allow:
        a = a.lower().rstrip(".")
        if a == "*" or host == a or (a.startswith("*.") and (host.endswith(a[1:]) or host == a[2:])):
            return True
    return False


def _http_impl(method: str, url: str, auth: str | None, allow: list[str] | None = None) -> Callable[[dict[str, Any]], Awaitable[Any]]:
    def do(args: dict[str, Any]) -> Any:
        target = url.format(**{k: urllib.parse.quote(str(v)) for k, v in args.items()})
        host = urllib.parse.urlsplit(target).hostname or ""
        if allow is not None and not host_allowed(host, allow):
            raise ToolCallError("NETWORK_DENIED", f"{host} is not in the agent's permissions.network.allow")
        data = None
        headers = {"Accept": "application/json", "User-Agent": "uaps"}
        if method in ("GET", "DELETE"):
            rest = {k: v for k, v in args.items() if "{" + k + "}" not in url}
            if rest:
                target += ("&" if "?" in target else "?") + urllib.parse.urlencode(rest)
        else:
            data = json.dumps(args).encode()
            headers["Content-Type"] = "application/json"
        token = secret(auth)
        if auth and not token:
            raise ToolCallError("MISSING_SECRET", f"{auth} is not set in the environment")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        req = urllib.request.Request(target, data=data, method=method, headers=headers)
        with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310 - URL comes from the project's own tool contract
            body = resp.read().decode()
        try:
            return json.loads(body)
        except json.JSONDecodeError:
            return body

    async def call(args: dict[str, Any]) -> Any:
        return await asyncio.to_thread(do, args)

    return call


_PY_TO_JSON = {str: "string", int: "integer", float: "number", bool: "boolean", list: "array", dict: "object"}


def schema_from_callable(fn: Callable[..., Any]) -> dict[str, Any]:
    """A JSON Schema for a Python function's keyword parameters (used for MCP overrides in tests)."""
    props: dict[str, Any] = {}
    required: list[str] = []
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return {"type": "object"}
    for name, p in sig.parameters.items():
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        t = _PY_TO_JSON.get(p.annotation if isinstance(p.annotation, type) else None)
        props[name] = {"type": t} if t else {}
        if p.default is inspect.Parameter.empty:
            required.append(name)
    out: dict[str, Any] = {"type": "object", "properties": props}
    if required:
        out["required"] = required
    return out


# ---------------------------------------------------------------- building an agent's tools

OverrideMap = dict[str, Callable[..., Any]]


def agent_tools(
    bundle: ProjectBundle,
    agent: Loaded[Agent],
    *,
    overrides: OverrideMap | None = None,
    mcp: "Any | None" = None,
) -> list[PortableTool]:
    """Every tool this agent may call, with effective approval rules applied.

    ``overrides`` replaces implementations by reference (``tool:x`` or
    ``mcp:server/tool``); tests and evals use it to avoid real side effects.
    ``mcp`` is an :class:`uaps.runtime.mcp.McpPool` for MCP tools.
    """
    overrides = overrides or {}
    out: list[PortableTool] = []
    for binding in agent.doc.spec.tool_bindings():
        rt = resolve_tool(bundle, agent.doc, binding)
        if rt is None:
            raise RunError(f"{binding.ref} does not resolve; run uaps validate")
        denied = policy_denial(bundle, agent.doc, binding.ref, rt.side_effects)
        if denied:
            raise RunError(f"agent {agent.name!r} cannot bind {binding.ref}: {denied}")
        r = Ref.parse(binding.ref)
        if r.kind == "tool":
            t = bundle.tools[r.name]
            ts = t.doc.spec
            if binding.ref in overrides:
                impl = _as_async(overrides[binding.ref])
            elif hasattr(ts.implementation, "python"):
                impl = _as_async(load_python_callable(bundle, ts.implementation.python, t.path))  # type: ignore[union-attr]
            else:
                h = ts.implementation.http  # type: ignore[union-attr]
                net = effective_permissions(bundle, agent.doc).network
                impl = _http_impl(h.method, h.url, h.auth, list(net.allow) if net is not None else None)
            out.append(PortableTool(
                ref=binding.ref, name=safe_name(binding.ref), description=ts.description, input_schema=ts.input,
                output_schema=ts.output, side_effects=rt.side_effects, approval=rt.approval, impl=impl,
                timeout=ts.timeout_seconds, retries=ts.retries.max if ts.retries else 0,
            ))
        else:
            if binding.ref in overrides:
                impl = _as_async(overrides[binding.ref])
                desc, schema = f"{r.name} (from MCP server {r.server})", schema_from_callable(overrides[binding.ref])
                if mcp is not None and mcp.has(binding.ref):
                    desc, schema = mcp.describe(binding.ref)
            elif mcp is not None:
                desc, schema = mcp.describe(binding.ref)
                impl = mcp.caller(binding.ref)
            else:
                raise RunError(f"{binding.ref} needs an MCP connection; pass an McpPool or an override")
            out.append(PortableTool(
                ref=binding.ref, name=safe_name(binding.ref), description=desc, input_schema=schema, output_schema=None,
                side_effects=rt.side_effects, approval=rt.approval, impl=impl,
            ))
    out += skill_tools(bundle, agent)
    return out


def skill_tools(bundle: ProjectBundle, agent: Loaded[Agent]) -> list[PortableTool]:
    """Agent Skills progressive disclosure: one ``load_skill`` tool that returns a SKILL.md body."""
    skills = [bundle.skills[Ref.parse(s).name] for s in agent.doc.spec.skills if Ref.parse(s).name in bundle.skills]
    local = {s.name: s for s in skills if s.frontmatter is not None}
    if not local:
        return []

    async def load(args: dict[str, Any]) -> Any:
        s = local.get(args.get("name", ""))
        if s is None:
            raise ToolCallError("UNKNOWN_SKILL", f"no skill named {args.get('name')!r}; available: {', '.join(sorted(local))}")
        return s.body

    return [PortableTool(
        ref="skill:load", name="load_skill",
        description="Load the full instructions of one of your skills by name before you use it.",
        input_schema={"type": "object", "required": ["name"], "properties": {"name": {"type": "string", "enum": sorted(local)}}},
        output_schema=None, side_effects="none", approval="never", impl=load, kind="skill-loader",
    )]


def skills_preamble(bundle: ProjectBundle, agent: Loaded[Agent]) -> str:
    """The skill list added to an agent's instructions (name and description only)."""
    lines = []
    for s in agent.doc.spec.skills:
        sk = bundle.skills.get(Ref.parse(s).name)
        if sk and sk.frontmatter:
            lines.append(f"- {sk.name}: {sk.frontmatter.description}")
    if not lines:
        return ""
    return "\n\n## Skills\nYou have these skills. Call load_skill with a skill's name to read its instructions before using it.\n" + "\n".join(lines)
