"""Runner plugins that ship with UAPS: ``promptfoo`` and ``ragas``.

They are registered under the ``uaps.runners`` entry-point group like any
third-party runner, so ``promptfoo/<assertion>`` and ``ragas/<metric>`` work in
an eval suite once their tools are available.
"""
from __future__ import annotations

from typing import Any

from ..metrics import CaseRun, as_text, get_path


def case_question(run: CaseRun, path: str | None) -> str:
    """The user's question for a case: ``params.question`` as a path into the input, else the input's text."""
    if path:
        return as_text(get_path(run.input, path))
    if isinstance(run.input, str):
        return run.input
    if isinstance(run.input, dict):
        for k in ("question", "query", "message", "topic", "input"):
            if isinstance(run.input.get(k), str):
                return run.input[k]
    return as_text(run.input)


def case_response(run: CaseRun, path: str | None) -> str:
    return as_text(get_path(run.output, path))


def case_reference(run: CaseRun, path: str | None) -> str | None:
    if run.expected is None:
        return None
    value = get_path(run.expected, path) if path else run.expected
    if isinstance(value, list):
        return " ".join(as_text(v) for v in value)
    return None if value is None else as_text(value)


def case_contexts(run: CaseRun, tools: list[str] | None) -> list[str]:
    """Retrieved passages: results of the named tools in the trace, or the case's ``context``."""
    if tools:
        out: list[str] = []
        for e in run.trace.of("tool.result"):
            if e.name in tools:
                res: Any = e.data.get("result")
                if isinstance(res, list):
                    items = res
                elif isinstance(res, dict):
                    items = res.get("passages") or res.get("results") or [res]
                else:
                    items = [res]
                out += [as_text(i.get("text", i)) if isinstance(i, dict) else as_text(i) for i in items]
        return out
    ctx = run.context
    if ctx is None:
        return []
    return [as_text(c) for c in ctx] if isinstance(ctx, list) else [as_text(ctx)]
