"""A2A (Agent2Agent) support: Agent Cards, a JSON-RPC server handler and a client.

Follows the A2A 1.0 JSON-RPC binding (``SendMessage``, ``A2A-Version: 1.0``)
and also accepts and speaks 0.3 (``message/send`` with ``kind`` fields),
which is what a server must assume when the ``A2A-Version`` header is absent.

- :func:`agent_card` builds the card for an agent with ``spec.a2a``.
- :func:`handle_jsonrpc` answers one JSON-RPC request by running the agent.
- :class:`A2AClient` calls a remote agent by its card URL; the engine uses it
  for ``remote-agent`` workflow steps and ``handoffs: [{a2a: <card>}]``.
"""
from __future__ import annotations

import asyncio
import json
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

from ._version import __version__
from .loader import Loaded, ProjectBundle
from .models import Agent

PROTOCOL_VERSION = "1.0"
WELL_KNOWN = "/.well-known/agent-card.json"
MEDIA_JSON = "application/json"
MEDIA_TEXT = "text/plain"


class A2AError(Exception):
    pass


# ------------------------------------------------------------------ cards

def agent_card(bundle: ProjectBundle, agent: Loaded[Agent], base_url: str) -> dict[str, Any]:
    """An A2A 1.0 Agent Card for ``agent``, served at ``<base_url>/a2a/<agent>``."""
    spec = agent.doc.spec
    a2a = spec.a2a
    skills = [s.model_dump(by_alias=True, exclude_none=True) for s in (a2a.skills if a2a else [])]
    for s in skills:
        s.setdefault("tags", [])
    if not skills:
        skills = [{"id": agent.name, "name": agent.name.replace("-", " ").title(), "description": spec.role, "tags": []}]
    modes_in = [MEDIA_JSON] if spec.input else [MEDIA_TEXT, MEDIA_JSON]
    modes_out = [MEDIA_JSON] if spec.output else [MEDIA_TEXT]
    card: dict[str, Any] = {
        "name": agent.name,
        "description": agent.doc.metadata.description or spec.role,
        "supportedInterfaces": [{"url": endpoint(base_url, agent.name), "protocolBinding": "JSONRPC", "protocolVersion": PROTOCOL_VERSION}],
        "version": agent.doc.metadata.version or bundle.project.metadata.version or "0.1.0",
        "capabilities": {"streaming": False, "pushNotifications": False},
        "defaultInputModes": modes_in,
        "defaultOutputModes": modes_out,
        "skills": skills,
    }
    owners = bundle.project.spec.owners
    if owners:
        card["provider"] = {"organization": owners[0], "url": base_url}
    return card


def endpoint(base_url: str, agent: str) -> str:
    return base_url.rstrip("/") + f"/a2a/{agent}"


def exposed_agents(bundle: ProjectBundle) -> list[Loaded[Agent]]:
    return [a for a in bundle.agents.values() if a.doc.spec.a2a and a.doc.spec.a2a.expose]


# ------------------------------------------------------------------ messages

def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{datetime.now(timezone.utc).microsecond // 1000:03d}Z"


def parts_to_value(parts: list[dict[str, Any]]) -> Any:
    """What a message's parts carry: the first data part, else the text (parsed as JSON when it is JSON)."""
    for p in parts or []:
        if "data" in p and (p.get("kind") in (None, "data")):
            return p["data"]
    text = "".join(p.get("text", "") for p in parts or [] if "text" in p)
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return text


def value_to_parts(value: Any, legacy: bool) -> list[dict[str, Any]]:
    if isinstance(value, str):
        return [{"kind": "text", "text": value}] if legacy else [{"text": value, "mediaType": MEDIA_TEXT}]
    return [{"kind": "data", "data": value}] if legacy else [{"data": value, "mediaType": MEDIA_JSON}]


def _task(value: Any, context_id: str, legacy: bool, failed: str | None = None) -> dict[str, Any]:
    state = ("failed" if failed else "completed") if legacy else ("TASK_STATE_FAILED" if failed else "TASK_STATE_COMPLETED")
    task: dict[str, Any] = {"id": uuid.uuid4().hex, "contextId": context_id, "status": {"state": state, "timestamp": _now()}}
    if failed:
        msg = {"messageId": uuid.uuid4().hex, "role": "agent" if legacy else "ROLE_AGENT", "parts": value_to_parts(failed, legacy)}
        if legacy:
            msg["kind"] = "message"
        task["status"]["message"] = msg
    else:
        task["artifacts"] = [{"artifactId": uuid.uuid4().hex, "name": "result", "parts": value_to_parts(value, legacy)}]
    if legacy:
        task["kind"] = "task"
    return task


RunFn = Callable[[Any], Awaitable[Any]]


async def handle_jsonrpc(request: Any, run: RunFn, *, version_header: str | None = None) -> dict[str, Any]:
    """Answer one JSON-RPC 2.0 request: ``SendMessage`` (1.0) or ``message/send`` (0.3) runs the agent."""
    rid = request.get("id") if isinstance(request, dict) else None

    def error(code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}

    if not isinstance(request, dict) or request.get("jsonrpc") != "2.0" or "method" not in request:
        return error(-32600, "Invalid Request")
    method = request["method"]
    if method not in ("SendMessage", "message/send"):
        return error(-32601, f"Method not found: {method}")
    legacy = method == "message/send" or (not version_header and method != "SendMessage")
    params = request.get("params") or {}
    message = params.get("message") if isinstance(params, dict) else None
    if not isinstance(message, dict) or not isinstance(message.get("parts"), list) or not message["parts"]:
        return error(-32602, "Invalid parameters: params.message with parts is required")
    context_id = message.get("contextId") or uuid.uuid4().hex
    try:
        output = await run(parts_to_value(message["parts"]))
    except Exception as e:  # noqa: BLE001 - reported to the caller as a failed task
        task = _task(None, context_id, legacy, failed=f"{type(e).__name__}: {e}")
    else:
        task = _task(output, context_id, legacy)
    return {"jsonrpc": "2.0", "id": rid, "result": task if legacy else {"task": task}}


# ------------------------------------------------------------------ client

class A2AClient:
    """Calls remote agents by Agent Card URL over the JSON-RPC binding (A2A 1.0, or 0.3 when the card says so)."""

    def __init__(self, *, headers: dict[str, str] | None = None, timeout: float = 120.0,
                 fetch: Callable[[str, bytes | None, dict[str, str]], Any] | None = None):
        self.headers = dict(headers or {})
        self.timeout = timeout
        self._fetch = fetch or self._http
        self._cards: dict[str, dict[str, Any]] = {}

    def _http(self, url: str, body: bytes | None, headers: dict[str, str]) -> Any:
        req = urllib.request.Request(url, data=body, headers={"User-Agent": f"uaps/{__version__}", **self.headers, **headers},
                                     method="POST" if body is not None else "GET")
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:  # noqa: S310 - the card URL comes from the project
            return json.loads(resp.read().decode())

    def card(self, card_url: str) -> dict[str, Any]:
        if card_url not in self._cards:
            card = self._fetch(card_url, None, {"Accept": MEDIA_JSON})
            if not isinstance(card, dict) or "name" not in card:
                raise A2AError(f"{card_url} did not return an Agent Card")
            self._cards[card_url] = card
        return self._cards[card_url]

    @staticmethod
    def interface(card: dict[str, Any], card_url: str) -> tuple[str, str]:
        """``(url, protocol version)`` of the card's JSON-RPC interface."""
        for i in card.get("supportedInterfaces") or []:
            if str(i.get("protocolBinding", "")).upper() == "JSONRPC" and i.get("url"):
                return urllib.parse.urljoin(card_url, i["url"]), str(i.get("protocolVersion") or PROTOCOL_VERSION)
        if card.get("url") and str(card.get("preferredTransport", "JSONRPC")).upper() == "JSONRPC":  # 0.3 card
            return urllib.parse.urljoin(card_url, card["url"]), str(card.get("protocolVersion") or "0.3.0")
        raise A2AError(f"the Agent Card at {card_url} offers no JSON-RPC interface")

    def send(self, card_url: str, value: Any, skill: str | None = None) -> Any:
        card = self.card(card_url)
        url, version = self.interface(card, card_url)
        legacy = not version.startswith("1")
        message: dict[str, Any] = {"messageId": uuid.uuid4().hex, "role": "user" if legacy else "ROLE_USER",
                                   "parts": value_to_parts(value, legacy)}
        if legacy:
            message["kind"] = "message"
        if skill:
            message["metadata"] = {"skill": skill}
        req = {"jsonrpc": "2.0", "id": uuid.uuid4().hex, "method": "message/send" if legacy else "SendMessage",
               "params": {"message": message}}
        headers = {"Content-Type": MEDIA_JSON, "Accept": MEDIA_JSON}
        if not legacy:
            headers["A2A-Version"] = PROTOCOL_VERSION
        resp = self._fetch(url, json.dumps(req).encode(), headers)
        return result_value(resp, card.get("name", card_url))

    async def __call__(self, card_url: str, skill: str | None, args: Any) -> Any:
        """The engine's remote-agent client signature."""
        return await asyncio.to_thread(self.send, card_url, args, skill)


def result_value(resp: Any, who: str) -> Any:
    if not isinstance(resp, dict):
        raise A2AError(f"{who} returned an invalid JSON-RPC response")
    if resp.get("error"):
        e = resp["error"]
        raise A2AError(f"{who} returned error {e.get('code')}: {e.get('message')}")
    result = resp.get("result") or {}
    if "task" in result or "message" in result and "parts" not in result:  # 1.0 SendMessageResponse
        result = result.get("task") or result.get("message")
    if "parts" in result:  # a Message
        return parts_to_value(result["parts"])
    status = (result.get("status") or {})
    state = str(status.get("state", "")).lower().replace("task_state_", "").replace("_", "-")
    if state in ("failed", "rejected", "canceled"):
        why = parts_to_value((status.get("message") or {}).get("parts") or [])
        raise A2AError(f"{who} {state} the task: {why}")
    if state in ("input-required", "auth-required"):
        raise A2AError(f"{who} needs {state.replace('-required', '')} to go on, which a UAPS step cannot give")
    artifacts = result.get("artifacts") or []
    if artifacts:
        return parts_to_value(artifacts[-1].get("parts") or [])
    msg = status.get("message") or {}
    return parts_to_value(msg.get("parts") or [])
