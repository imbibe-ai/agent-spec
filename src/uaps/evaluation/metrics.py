"""Built-in metrics (SPECIFICATION.md section 7) and the metric plugin interface.

A metric scores one run of one case: ``score`` in 0..1 and ``passed``.
External runners (promptfoo, RAGAS, DeepEval, Inspect, OpenAI Evals) register
metrics through the ``uaps.runners`` entry-point group; a metric whose
runner is not installed is reported as skipped, never as passed.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from importlib.metadata import entry_points
from typing import Any, Awaitable, Callable, Protocol

from jsonschema import Draft202012Validator

from ..models.eval_suite import Metric
from ..runtime.context import RunTrace


@dataclass
class CaseRun:
    """One run of one dataset case."""

    case_id: str
    input: Any
    expected: Any
    context: Any
    output: Any = None
    error: str | None = None
    trace: RunTrace = field(default_factory=RunTrace)
    latency_ms: float = 0.0
    repetition: int = 1


class MetricSkipped(Exception):
    """Raised by a metric that cannot run in this evaluation (for example a model-graded metric in an offline run)."""


@dataclass
class Score:
    score: float
    passed: bool
    explanation: str = ""
    label: str | None = None


class MetricContext(Protocol):
    output_schema: dict[str, Any] | None

    async def judge(self, metric: Metric, run: CaseRun) -> Score: ...


MetricFn = Callable[[Metric, CaseRun, MetricContext], Awaitable[Score]]


def get_path(value: Any, path: str | None) -> Any:
    """``a.b[0].c`` inside a value; ``None`` when missing."""
    if not path:
        return value
    for part in re.findall(r"[^.\[\]]+|\[\d+\]", path):
        if part.startswith("["):
            i = int(part[1:-1])
            value = value[i] if isinstance(value, list) and i < len(value) else None
        else:
            value = value.get(part) if isinstance(value, dict) else None
        if value is None:
            return None
    return value


def as_text(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, sort_keys=True, default=str)


def _bool(ok: bool, why: str = "") -> Score:
    return Score(1.0 if ok else 0.0, ok, why)


async def exact_match(m: Metric, run: CaseRun, ctx: MetricContext) -> Score:
    got = get_path(run.output, m.params.get("path"))
    want = run.expected.get(m.params["field"]) if m.params.get("field") and isinstance(run.expected, dict) else run.expected
    return _bool(got == want, "" if got == want else f"expected {as_text(want)[:200]}, got {as_text(got)[:200]}")


async def contains(m: Metric, run: CaseRun, ctx: MetricContext) -> Score:
    text = as_text(get_path(run.output, m.params.get("path")))
    values = m.params.get("values")
    if values is None:
        values = run.expected if isinstance(run.expected, list) else [run.expected] if isinstance(run.expected, str) else []
    if not m.params.get("caseSensitive", False):
        text, values = text.lower(), [str(v).lower() for v in values]
    missing = [v for v in values if str(v) not in text]
    return _bool(not missing, f"missing: {', '.join(map(str, missing))}" if missing else "")


async def regex(m: Metric, run: CaseRun, ctx: MetricContext) -> Score:
    text = as_text(get_path(run.output, m.params.get("path")))
    ok = re.search(m.params.get("pattern", ""), text) is not None
    return _bool(ok, "" if ok else f"no match for {m.params.get('pattern')!r}")


async def json_schema(m: Metric, run: CaseRun, ctx: MetricContext) -> Score:
    schema = m.params.get("schema") or ctx.output_schema
    if not schema:
        return Score(0.0, False, "no schema: set params.schema or give the target an output schema", label="error")
    errors = sorted(Draft202012Validator(schema).iter_errors(run.output), key=str)
    return _bool(not errors, errors[0].message if errors else "")


async def tool_called(m: Metric, run: CaseRun, ctx: MetricContext) -> Score:
    called = set(run.trace.tool_calls())
    need = [t for t in m.params.get("tools", []) if t not in called]
    bad = [t for t in m.params.get("forbid", []) if t in called]
    why = "; ".join(x for x in (f"not called: {', '.join(need)}" if need else "", f"forbidden: {', '.join(bad)}" if bad else "") if x)
    return _bool(not need and not bad, why)


async def llm_judge(m: Metric, run: CaseRun, ctx: MetricContext) -> Score:
    return await ctx.judge(m, run)


BUILTIN: dict[str, MetricFn] = {
    "exact-match": exact_match,
    "contains": contains,
    "regex": regex,
    "json-schema": json_schema,
    "tool-called": tool_called,
    "llm-judge": llm_judge,
}


class RunnerPlugin(Protocol):
    """An external eval runner: ``metrics()`` maps metric names to functions with the MetricFn signature."""

    name: str

    def metrics(self) -> dict[str, MetricFn]: ...


def runner_plugins() -> dict[str, Any]:
    out: dict[str, Any] = {}
    for ep in entry_points(group="uaps.runners"):
        try:
            out[ep.name] = ep.load()()
        except Exception:  # a broken plugin must not break evaluation of other metrics
            continue
    return out


def resolve(metric: Metric, plugins: dict[str, Any]) -> MetricFn | None:
    if metric.runner == "builtin":
        return BUILTIN.get(metric.metric_name)
    plugin = plugins.get(metric.runner)
    return plugin.metrics().get(metric.metric_name) if plugin else None
