"""Connections to the MCP servers declared in the manifest (needs the ``mcp`` package: ``pip install uaps[mcp]``)."""
from __future__ import annotations

import contextlib
import json
from typing import Any, Awaitable, Callable

from ..loader import ProjectBundle
from ..refs import Ref
from .context import RunError
from .env import secret


class McpPool:
    """Opens each server once per run and exposes only the tools in its allowTools."""

    def __init__(self, bundle: ProjectBundle, servers: list[str]):
        self.bundle = bundle
        self.servers = servers
        self._stack = contextlib.AsyncExitStack()
        self._sessions: dict[str, Any] = {}
        self._tools: dict[str, Any] = {}

    async def __aenter__(self) -> "McpPool":
        try:
            from mcp import ClientSession, StdioServerParameters
            from mcp.client.stdio import stdio_client
        except ImportError as e:  # pragma: no cover
            raise RunError("MCP tools need the mcp package: uv add 'uaps[mcp]' or pip install 'uaps[mcp]'") from e
        for name in self.servers:
            srv = self.bundle.project.spec.mcp_server(name)
            if srv is None:
                raise RunError(f"MCP server {name!r} is not declared")
            if srv.transport == "stdio":
                params = StdioServerParameters(command=srv.command or "", args=list(srv.args))  # default: a safe subset of the environment, no secrets
                read, write = await self._stack.enter_async_context(stdio_client(params))
            else:
                from mcp.client import streamable_http as sh

                headers = {}
                if srv.auth and srv.auth.token:
                    tok = secret(srv.auth.token)
                    if tok:
                        headers["Authorization"] = f"Bearer {tok}"
                if hasattr(sh, "streamable_http_client"):  # mcp >= 1.24 (httpx) and 2.x (httpx2): headers go on the client
                    try:
                        import httpx2 as httpx_mod  # type: ignore[import-not-found]
                    except ImportError:
                        import httpx as httpx_mod
                    client = await self._stack.enter_async_context(httpx_mod.AsyncClient(headers=headers))
                    streams = await self._stack.enter_async_context(sh.streamable_http_client(srv.url or "", http_client=client))
                else:  # older mcp 1.x
                    streams = await self._stack.enter_async_context(sh.streamablehttp_client(srv.url or "", headers=headers))
                read, write = streams[0], streams[1]
            session = await self._stack.enter_async_context(ClientSession(read, write))
            await session.initialize()
            self._sessions[name] = session
            listed = await session.list_tools()
            for t in listed.tools:
                if t.name in srv.allow_tools:
                    self._tools[f"mcp:{name}/{t.name}"] = t
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self._stack.aclose()

    def has(self, ref: str) -> bool:
        return ref in self._tools

    def describe(self, ref: str) -> tuple[str, dict[str, Any]]:
        t = self._tools.get(ref)
        if t is None:
            raise RunError(f"{ref} is not offered by its MCP server (or not in allowTools)")
        schema = _attr(t, "input_schema", "inputSchema") or {"type": "object"}
        return t.description or t.name, dict(schema)

    def caller(self, ref: str) -> Callable[[dict[str, Any]], Awaitable[Any]]:
        r = Ref.parse(ref)
        session = self._sessions[r.server or ""]

        async def call(args: dict[str, Any]) -> Any:
            res = await session.call_tool(r.name, args)
            if _attr(res, "is_error", "isError"):
                from .tools import ToolCallError

                raise ToolCallError("MCP_ERROR", _content_text(res.content))
            structured = _attr(res, "structured_content", "structuredContent")
            if structured:
                return structured.get("result", structured) if isinstance(structured, dict) and set(structured) == {"result"} else structured
            text = _content_text(res.content)
            try:
                return json.loads(text)
            except (json.JSONDecodeError, TypeError):
                return text

        return call


def _attr(obj: Any, *names: str) -> Any:
    """mcp 2.x renamed camelCase attributes to snake_case; read either."""
    for n in names:
        v = getattr(obj, n, None)
        if v is not None:
            return v
    return None


def _content_text(content: Any) -> str:
    parts = []
    for c in content or []:
        parts.append(getattr(c, "text", None) or json.dumps(getattr(c, "model_dump", lambda: str(c))(), default=str))
    return "\n".join(parts)


def servers_needed(bundle: ProjectBundle, agents: list[str], overrides: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for a in agents:
        for b in bundle.agents[a].doc.spec.tool_bindings():
            r = Ref.parse(b.ref)
            if r.kind == "mcp" and b.ref not in overrides and r.server not in out:
                out.append(r.server or "")
    return out
