"""``uaps serve``: run a project as an HTTP service, with A2A for exposed agents.

Endpoints:

- ``GET /healthz``: liveness and what is served.
- ``POST /run``: ``{"target": "agent:x" | "workflow:y" (default: the entrypoint), "input": ...}``
  returns ``{"output", "steps", "usage"}``.
- ``GET /.well-known/agent-card.json``: the Agent Card of the default exposed agent
  (the entrypoint if it is exposed, else the first exposed agent).
- ``GET /a2a/<agent>/.well-known/agent-card.json`` and ``POST /a2a/<agent>``: the agent's
  card and its A2A JSON-RPC endpoint (``SendMessage``, or ``message/send`` for A2A 0.3).

Human approvals are denied unless the server is started with ``approvals=approve_all``
(``--yes``): a service has nobody to ask. Only standard-library HTTP is used.
"""
from __future__ import annotations

import asyncio
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from ._version import __version__
from .a2a import WELL_KNOWN, agent_card, exposed_agents, handle_jsonrpc
from .loader import ProjectBundle
from .refs import Ref
from .runtime.context import deny_all

MAX_BODY = 10 * 1024 * 1024


class UapsServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], bundle: ProjectBundle, target: str, *, public_url: str | None = None,
                 run_kwargs: dict[str, Any] | None = None, allow_run: bool = True):
        super().__init__(address, _Handler)
        from .adapters import get_adapter

        self.bundle = bundle
        self.adapter = get_adapter(target)
        self.run_kwargs = {"approvals": deny_all, **(run_kwargs or {})}
        self.allow_run = allow_run
        host, port = self.server_address[:2]
        self.public_url = (public_url or os.environ.get("UAPS_PUBLIC_URL") or f"http://{host}:{port}").rstrip("/")
        self.exposed = {a.name: a for a in exposed_agents(bundle)}

    def default_agent(self) -> str | None:
        ep = self.bundle.project.spec.entrypoint
        if ep and ep.startswith("agent:") and Ref.parse(ep).name in self.exposed:
            return Ref.parse(ep).name
        return next(iter(self.exposed), None)

    def card(self, name: str) -> dict[str, Any]:
        return agent_card(self.bundle, self.exposed[name], self.public_url)

    def execute(self, target: str | None, value: Any) -> Any:
        return asyncio.run(self.adapter.arun(self.bundle, target, value, **self.run_kwargs))


class _Handler(BaseHTTPRequestHandler):
    server: UapsServer
    server_version = f"uaps/{__version__}"

    def log_message(self, fmt: str, *args: Any) -> None:  # quiet by default; UAPS_SERVE_LOG=1 to log requests
        if os.environ.get("UAPS_SERVE_LOG") == "1":
            super().log_message(fmt, *args)

    def _send(self, status: int, body: Any, content_type: str = "application/json") -> None:
        data = json.dumps(body, default=str).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self) -> Any:
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            raise ValueError("request body too large")
        raw = self.rfile.read(n) if n else b""
        return json.loads(raw or b"null")

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0].rstrip("/") or "/"
        srv = self.server
        if path == "/healthz":
            return self._send(200, {"ok": True, "project": srv.bundle.name, "target": srv.adapter.name, "a2a": sorted(srv.exposed)})
        if path == WELL_KNOWN:
            name = srv.default_agent()
            return self._send(200, srv.card(name)) if name else self._send(404, {"error": "no agent is exposed over A2A"})
        if path.startswith("/a2a/") and path.endswith(WELL_KNOWN):
            name = path[len("/a2a/"):-len(WELL_KNOWN)]
            return self._send(200, srv.card(name)) if name in srv.exposed else self._send(404, {"error": f"agent {name!r} is not exposed"})
        self._send(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0].rstrip("/")
        srv = self.server
        try:
            body = self._body()
        except (ValueError, json.JSONDecodeError) as e:
            if path.startswith("/a2a/"):
                return self._send(200, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {e}"}})
            return self._send(400, {"error": str(e)})
        if path.startswith("/a2a/"):
            name = path[len("/a2a/"):]
            if name not in srv.exposed:
                return self._send(404, {"error": f"agent {name!r} is not exposed"})

            async def run(value: Any) -> Any:
                return (await asyncio.to_thread(srv.execute, f"agent:{name}", value)).output

            resp = asyncio.run(handle_jsonrpc(body, run, version_header=self.headers.get("A2A-Version")))
            return self._send(200, resp)
        if path == "/run":
            if not srv.allow_run:
                return self._send(404, {"error": "not found"})
            if not isinstance(body, dict):
                return self._send(400, {"error": 'send {"input": ..., "target": "agent:x"}'})
            try:
                res = srv.execute(body.get("target"), body.get("input"))
            except Exception as e:  # noqa: BLE001 - reported to the caller
                return self._send(500, {"error": f"{type(e).__name__}: {e}"})
            u = res.trace.usage
            return self._send(200, {"output": res.output, "steps": res.steps, "usage": {
                "inputTokens": u.input_tokens, "outputTokens": u.output_tokens, "costUsd": u.cost_usd}})
        self._send(404, {"error": "not found"})


def make_server(bundle: ProjectBundle, target: str, host: str = "127.0.0.1", port: int = 8080, **kw: Any) -> UapsServer:
    return UapsServer((host, port), bundle, target, **kw)


def serve_in_thread(server: UapsServer) -> threading.Thread:
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return t
