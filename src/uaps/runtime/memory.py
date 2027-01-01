"""Long-term memory for agents (``spec.memory.longTerm``), emulated by the UAPS runtime on every target.

An agent with long-term memory gets two tools, ``remember`` and ``recall``,
backed by a :class:`MemoryStore`. The default store keeps one JSON Lines file
per scope under ``.uaps/memory/`` in the project. ``scope`` decides who shares
memories: ``agent`` (this agent, every user), ``user`` (this agent and user),
``session`` (one engine run) or ``global`` (every agent).
"""
from __future__ import annotations

import datetime as _dt
import json
import re
import threading
import uuid
from pathlib import Path
from typing import Any, Protocol

from ..loader import Loaded
from ..models import Agent
from .tools import PortableTool, ToolCallError

_WORD = re.compile(r"[a-z0-9]+")
_STOP = frozenset("a an and are as at be by for from has have i in is it its me my of on or that the this to was were will with you your".split())


def _terms(text: str) -> list[str]:
    out = []
    for w in _WORD.findall(text.lower()):
        if w in _STOP:
            continue
        for suf in ("ing", "ed", "es", "s"):
            if len(w) > len(suf) + 2 and w.endswith(suf):
                w = w[: -len(suf)]
                break
        out.append(w)
    return out


def _now() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)


class MemoryStore(Protocol):
    def add(self, scope: str, text: str, meta: dict[str, Any]) -> dict[str, Any]: ...
    def search(self, scope: str, query: str, k: int, max_age_days: int | None) -> list[dict[str, Any]]: ...


class InMemoryStore:
    """Memories held in process; used by tests and short-lived runs."""

    def __init__(self) -> None:
        self.items: dict[str, list[dict[str, Any]]] = {}
        self._lock = threading.Lock()

    def _all(self, scope: str) -> list[dict[str, Any]]:
        return list(self.items.get(scope, []))

    def add(self, scope: str, text: str, meta: dict[str, Any]) -> dict[str, Any]:
        item = {"id": uuid.uuid4().hex[:12], "text": text, "at": _now().isoformat(), **meta}
        with self._lock:
            self.items.setdefault(scope, []).append(item)
        return item

    def search(self, scope: str, query: str, k: int, max_age_days: int | None) -> list[dict[str, Any]]:
        return rank(self._all(scope), query, k, max_age_days)


class FileMemoryStore(InMemoryStore):
    """One JSON Lines file per scope under ``root`` (default ``<project>/.uaps/memory``)."""

    def __init__(self, root: Path):
        super().__init__()
        self.root = Path(root)

    def _file(self, scope: str) -> Path:
        return self.root / (re.sub(r"[^A-Za-z0-9_.-]", "_", scope) + ".jsonl")

    def _all(self, scope: str) -> list[dict[str, Any]]:
        f = self._file(scope)
        if not f.is_file():
            return []
        out = []
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return out

    def add(self, scope: str, text: str, meta: dict[str, Any]) -> dict[str, Any]:
        item = {"id": uuid.uuid4().hex[:12], "text": text, "at": _now().isoformat(), **meta}
        f = self._file(scope)
        with self._lock:
            f.parent.mkdir(parents=True, exist_ok=True)
            with f.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(item, sort_keys=True) + "\n")
        return item


def rank(items: list[dict[str, Any]], query: str, k: int, max_age_days: int | None) -> list[dict[str, Any]]:
    """Memories that share terms with ``query``, most shared terms first, then newest; all newest first for an empty query."""
    if max_age_days is not None:
        cutoff = _now() - _dt.timedelta(days=max_age_days)
        items = [i for i in items if _dt.datetime.fromisoformat(i["at"]) >= cutoff]
    q = set(_terms(query))
    scored = []
    for n, i in enumerate(items):
        score = len(q & set(_terms(i["text"]))) if q else 0
        if q and score == 0:
            continue
        scored.append((score, n, i))
    scored.sort(key=lambda t: (-t[0], -t[1]))
    return [{"id": i["id"], "text": i["text"], "at": i["at"]} for _, _, i in scored[:k]]


def scope_key(agent: Loaded[Agent], user_id: str, session_id: str) -> str:
    lt = agent.doc.spec.memory.long_term if agent.doc.spec.memory else None
    scope = (lt.scope if lt and lt.scope else "agent")
    if scope == "global":
        return "global"
    if scope == "user":
        return f"user-{user_id}-{agent.name}"
    if scope == "session":
        return f"session-{session_id}-{agent.name}"
    return f"agent-{agent.name}"


def enabled(agent: Loaded[Agent]) -> bool:
    m = agent.doc.spec.memory
    return bool(m and m.long_term and m.long_term.enabled)


def memory_tools(agent: Loaded[Agent], store: MemoryStore, scope: str, ranker: Any = None) -> list[PortableTool]:
    lt = agent.doc.spec.memory.long_term  # type: ignore[union-attr]
    retention = lt.retention_days if lt else None

    async def remember(args: dict[str, Any]) -> Any:
        text = str(args.get("text", "")).strip()
        if not text:
            raise ToolCallError("INVALID_INPUT", "text is empty")
        item = store.add(scope, text, {"agent": agent.name})
        return {"saved": item["id"]}

    async def recall(args: dict[str, Any]) -> Any:
        query, k = str(args.get("query", "")), int(args.get("k", 5) or 5)
        if ranker is None or not query.strip():
            return store.search(scope, query, k, retention)
        import asyncio

        items = store.search(scope, "", 10_000, retention)  # every memory in scope, newest first
        if not items:
            return []
        scores = await asyncio.to_thread(ranker, [i["text"] for i in items], query)
        order = sorted(range(len(items)), key=lambda n: (-scores[n], n))
        return [items[n] for n in order[:k] if scores[n] > 0]

    return [
        PortableTool(ref="memory:remember", name="remember",
                     description="Save a fact worth keeping for later conversations, in one short sentence.",
                     input_schema={"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}},
                     output_schema=None, side_effects="none", approval="never", impl=remember, kind="memory"),
        PortableTool(ref="memory:recall", name="recall",
                     description="Look up facts you saved in earlier conversations.",
                     input_schema={"type": "object", "properties": {"query": {"type": "string"}, "k": {"type": "integer", "minimum": 1, "maximum": 20}}},
                     output_schema=None, side_effects="none", approval="never", impl=recall, kind="memory"),
    ]


MEMORY_PREAMBLE = ("\n\n## Memory\nYou have long-term memory. Call recall before answering when earlier conversations may help, "
                   "and call remember to save facts the user will expect you to know next time.")
