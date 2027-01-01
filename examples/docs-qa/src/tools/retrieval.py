"""A small, dependency-free retriever over knowledge/*.md (BM25 over paragraph chunks).

It stands in for a vector store so the example runs anywhere. Swap it for your
own retrieval tool (or an MCP server) without changing the agent: the agent
only sees the search-docs contract in tools/search-docs.yaml.
"""
from __future__ import annotations

import math
import re
from functools import lru_cache
from pathlib import Path

KNOWLEDGE = Path(__file__).resolve().parents[2] / "knowledge"
STOP = set("a an and are as at be by can do does for from how i in is it of on or the to what when where which with you your".split())


class RetrievalError(Exception):
    code = "NO_DOCUMENTS"


def _stem(t: str) -> str:
    """A crude stemmer: enough for 'reads'/'read' and 'configuration'/'config' to match."""
    if len(t) > 3 and t.endswith("s"):
        t = t[:-1]
    return t[:6]


def _tokens(text: str) -> list[str]:
    return [_stem(t) for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOP]


@lru_cache(maxsize=1)
def _index() -> tuple[list[tuple[str, str, list[str]]], dict[str, int], float]:
    chunks = []
    for path in sorted(KNOWLEDGE.glob("*.md")):
        paras = [p.strip() for p in path.read_text(encoding="utf-8").split("\n\n") if p.strip() and not p.startswith("#")]
        for i, p in enumerate(paras, 1):
            chunks.append((f"{path.name}#{i}", p, _tokens(p)))
    if not chunks:
        raise RetrievalError("the knowledge folder is empty")
    df: dict[str, int] = {}
    for _, _, toks in chunks:
        for t in set(toks):
            df[t] = df.get(t, 0) + 1
    avg = sum(len(t) for _, _, t in chunks) / len(chunks)
    return chunks, df, avg


def search_docs(query: str, k: int = 3) -> dict:
    chunks, df, avg = _index()
    q = _tokens(query)
    n = len(chunks)
    scored = []
    for source, text, toks in chunks:
        s = 0.0
        for t in q:
            tf = toks.count(t)
            if tf:
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                s += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * len(toks) / avg))
        if s > 0:
            scored.append((round(s, 4), source, text))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return {"passages": [{"source": src, "text": txt, "score": sc} for sc, src, txt in scored[:k]]}
