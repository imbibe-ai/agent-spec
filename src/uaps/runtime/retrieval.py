"""Retrieval pipelines (the Pipeline kind), emulated by the UAPS runtime on every target.

An agent that lists ``pipeline:<name>`` in ``spec.knowledge`` gets a
``search_<name>`` tool that returns the best passages from the pipeline's
documents. Documents are read from the project, split into chunks and
indexed with BM25 (no dependencies) or with an embedding model.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import threading
import urllib.request
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Sequence

from ..loader import Loaded, ProjectBundle
from ..models import Agent, Pipeline
from ..refs import Ref
from .context import RunError
from .env import resolve_model, secret
from .tools import PortableTool, ToolCallError

Embedder = Callable[[Sequence[str]], list[list[float]]]

_WORD = re.compile(r"[a-z0-9]+")
_STOP = frozenset(
    "a an and are as at be but by can do does for from has have how i if in into is it its me my of on or our so than that the "
    "their them then there these they this to was we were what when where which who why will with you your".split()
)


def terms(text: str) -> list[str]:
    """Lower-case words without stop words, with a light suffix stemmer."""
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


@dataclass
class Chunk:
    text: str
    source: str


# ------------------------------------------------------------------ reading and chunking

def read_documents(root: Path, pipeline: Pipeline) -> list[tuple[str, str]]:
    """``(source, text)`` for every document the pipeline's sources match, in a stable order."""
    docs: list[tuple[str, str]] = []
    for src in pipeline.spec.sources:
        for path in sorted(root.glob(src.path)):
            if not path.is_file():
                continue
            rel = path.relative_to(root).as_posix()
            fmt = src.format or ("jsonl" if path.suffix == ".jsonl" else "markdown" if path.suffix in (".md", ".markdown") else "text")
            text = path.read_text(encoding="utf-8", errors="replace")
            if fmt == "jsonl":
                for n, line in enumerate(text.splitlines(), 1):
                    if not line.strip():
                        continue
                    try:
                        row = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    value = row.get(src.text_field) if isinstance(row, dict) else None
                    if isinstance(value, str) and value.strip():
                        docs.append((f"{rel}#{row.get('id', n)}", value))
            else:
                docs.append((rel, text))
    return docs


def chunk(text: str, source: str, strategy: str, size: int, overlap: int) -> list[Chunk]:
    text = text.strip()
    if not text:
        return []
    if strategy == "fixed":
        step = max(1, size - overlap)
        return [Chunk(text[i:i + size].strip(), source) for i in range(0, len(text), step) if text[i:i + size].strip()]
    out: list[Chunk] = []
    current = ""
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        while len(para) > size:  # a paragraph longer than a chunk is split on its own
            if current:
                out.append(Chunk(current, source))
                current = ""
            out.append(Chunk(para[:size], source))
            para = para[size - overlap if overlap < size else size:]
        if current and len(current) + 2 + len(para) > size:
            out.append(Chunk(current, source))
            current = current[-overlap:] + "\n\n" + para if overlap else para
        else:
            current = f"{current}\n\n{para}" if current else para
    if current:
        out.append(Chunk(current, source))
    return out


# ------------------------------------------------------------------ indexes

class BM25:
    def __init__(self, texts: Sequence[str], k1: float = 1.5, b: float = 0.75):
        self.docs = [Counter(terms(t)) for t in texts]
        self.lengths = [sum(d.values()) for d in self.docs]
        self.avg = (sum(self.lengths) / len(self.lengths)) if self.lengths else 0.0
        df: Counter[str] = Counter()
        for d in self.docs:
            df.update(d.keys())
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.k1, self.b = k1, b

    def scores(self, query: str) -> list[float]:
        q = terms(query)
        out = []
        for d, length in zip(self.docs, self.lengths):
            s = 0.0
            for t in q:
                f = d.get(t, 0)
                if f:
                    s += self.idf.get(t, 0.0) * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * length / (self.avg or 1)))
            out.append(s)
        return out


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(x * x for x in b)) or 1.0
    return sum(x * y for x, y in zip(a, b)) / (na * nb)


def openai_embedder(cfg: Any) -> Embedder:
    """Embeddings from an OpenAI-compatible ``/embeddings`` endpoint (the model profile's endpoint, or OpenAI's)."""
    base = (cfg.endpoint or "https://api.openai.com/v1").rstrip("/")
    key = secret(cfg.api_key)

    def embed(texts: Sequence[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), 64):
            body = json.dumps({"model": cfg.model, "input": list(texts[i:i + 64])}).encode()
            headers = {"Content-Type": "application/json", "User-Agent": "uaps"}
            if key:
                headers["Authorization"] = f"Bearer {key}"
            req = urllib.request.Request(base + "/embeddings", data=body, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310 - endpoint comes from the project's model profile
                data = json.loads(resp.read().decode())
            out += [d["embedding"] for d in sorted(data["data"], key=lambda d: d["index"])]
        return out

    return embed


class PipelineIndex:
    """One built index: the chunks and either BM25 statistics or vectors."""

    def __init__(self, name: str, chunks: list[Chunk], kind: str, embedder: Embedder | None, cache: Path | None):
        self.name, self.chunks, self.kind = name, chunks, kind
        self.bm25 = BM25([c.text for c in chunks]) if kind == "bm25" else None
        self.embedder = embedder
        self.vectors: list[list[float]] = []
        if kind == "embedding":
            if embedder is None:
                raise RunError(f"pipeline {name!r} uses an embedding index but no embedder is configured")
            self.vectors = _cached_vectors(cache, [c.text for c in chunks], embedder)

    def search(self, query: str, k: int, min_score: float | None = None) -> list[dict[str, Any]]:
        if not self.chunks:
            return []
        if self.bm25 is not None:
            scores = self.bm25.scores(query)
        else:
            qv = self.embedder([query])[0]  # type: ignore[misc]
            scores = [_cosine(qv, v) for v in self.vectors]
        ranked = sorted(range(len(self.chunks)), key=lambda i: (-scores[i], i))
        out = []
        for i in ranked[:k]:
            if scores[i] <= 0 and self.bm25 is not None:
                break
            if min_score is not None and scores[i] < min_score:
                break
            out.append({"text": self.chunks[i].text, "source": self.chunks[i].source, "score": round(scores[i], 4)})
        return out


def _cached_vectors(cache: Path | None, texts: list[str], embedder: Embedder) -> list[list[float]]:
    known: dict[str, list[float]] = {}
    if cache is not None and cache.is_file():
        try:
            known = json.loads(cache.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            known = {}
    keys = [hashlib.sha256(t.encode()).hexdigest() for t in texts]
    missing = [(k, t) for k, t in zip(keys, texts) if k not in known]
    if missing:
        for (k, _), v in zip(missing, embedder([t for _, t in missing])):
            known[k] = v
        if cache is not None:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps({k: known[k] for k in keys}), encoding="utf-8")
    return [known[k] for k in keys]


_INDEXES: dict[tuple[str, str, str], PipelineIndex] = {}
_LOCK = threading.Lock()


def build_index(bundle: ProjectBundle, name: str, *, embedder: Embedder | None = None, environment: str | None = None) -> PipelineIndex:
    """Read, chunk and index a pipeline's documents; reused while the documents and settings stay the same."""
    lp = bundle.pipelines.get(name)
    if lp is None:
        raise RunError(f"pipeline {name!r} not found")
    spec = lp.doc.spec
    docs = read_documents(bundle.root, lp.doc)
    digest = hashlib.sha256(json.dumps([docs, spec.model_dump(mode="json")], sort_keys=True).encode()).hexdigest()
    key = (str(bundle.root), name, digest)
    with _LOCK:
        if key in _INDEXES and (_INDEXES[key].embedder is embedder or spec.index.type == "bm25"):
            return _INDEXES[key]
    chunks = [c for src, text in docs for c in chunk(text, src, spec.chunking.strategy, spec.chunking.size, spec.chunking.overlap)]
    if spec.index.type == "embedding" and embedder is None:
        if not spec.index.model:
            raise RunError(f"pipeline {name!r} uses an embedding index but names no model")
        embedder = openai_embedder(resolve_model(bundle, spec.index.model, environment))
    idx = PipelineIndex(name, chunks, spec.index.type, embedder, bundle.root / ".uaps" / "index" / f"{name}.json")
    with _LOCK:
        _INDEXES[key] = idx
    return idx


def knowledge_tools(bundle: ProjectBundle, agent: Loaded[Agent], *, embedder: Embedder | None = None,
                    environment: str | None = None) -> list[PortableTool]:
    out = []
    for ref in agent.doc.spec.knowledge:
        name = Ref.parse(ref).name
        lp = bundle.pipelines.get(name)
        if lp is None:
            raise RunError(f"{ref} does not resolve; run uaps validate")
        spec = lp.doc.spec

        def make(n: str = name, k_default: int = spec.retrieval.k, min_score: float | None = spec.retrieval.min_score) -> Any:
            async def search(args: dict[str, Any]) -> Any:
                query = str(args.get("query", "")).strip()
                if not query:
                    raise ToolCallError("INVALID_INPUT", "query is empty")
                import asyncio

                idx = await asyncio.to_thread(build_index, bundle, n, embedder=embedder, environment=environment)
                return await asyncio.to_thread(idx.search, query, int(args.get("k") or k_default), min_score)

            return search

        out.append(PortableTool(
            ref=f"pipeline:{name}", name="search_" + re.sub(r"\W", "_", name),
            description=(spec.description or f"Search the {name} documents.") + " Returns the most relevant passages with their source.",
            input_schema={"type": "object", "required": ["query"],
                          "properties": {"query": {"type": "string"}, "k": {"type": "integer", "minimum": 1, "maximum": 50}}},
            output_schema=None, side_effects="none", approval="never", impl=make(), kind="knowledge",
        ))
    return out
