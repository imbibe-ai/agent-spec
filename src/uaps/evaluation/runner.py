"""The built-in evaluation runner behind ``uaps evaluate``."""
from __future__ import annotations

import asyncio
import copy
import json
import math
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .._version import API_VERSION
from ..adapters import get_adapter
from ..loader import Loaded, ProjectBundle
from ..models import Agent, EvalSuite
from ..models.eval_suite import Metric
from ..refs import Ref
from ..runtime.context import ApprovalHandler, RunError, deny_all
from ..runtime.testing import Script
from ..runtime.tools import OverrideMap
from ..validator import load_dataset
from .metrics import CaseRun, MetricSkipped, Score, as_text, resolve, runner_plugins

JUDGE_SCHEMA = {
    "type": "object",
    "required": ["score"],
    "properties": {"score": {"type": "number", "minimum": 0, "maximum": 1}, "explanation": {"type": "string"}},
}


@dataclass
class MetricResult:
    name: str
    metric: str
    category: str
    scores: list[Score] = field(default_factory=list)
    skipped: str | None = None
    passed: bool = True
    mean: float | None = None
    pass_rate: float | None = None
    baseline: float | None = None
    reasons: list[str] = field(default_factory=list)


@dataclass
class SuiteResult:
    suite: str
    target: str
    build_target: str
    gate: bool
    cases: list[CaseRun] = field(default_factory=list)
    metrics: list[MetricResult] = field(default_factory=list)
    budgets: dict[str, Any] = field(default_factory=dict)
    passed: bool = True
    reasons: list[str] = field(default_factory=list)
    covers: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "apiVersion": API_VERSION,
            "suite": self.suite,
            "target": self.target,
            "buildTarget": self.build_target,
            "gate": self.gate,
            "passed": self.passed,
            "reasons": self.reasons,
            "covers": self.covers,
            "budgets": self.budgets,
            "metrics": [
                {"name": m.name, "metric": m.metric, "category": m.category, "passed": m.passed, "mean": m.mean,
                 "passRate": m.pass_rate, "baseline": m.baseline, "skipped": m.skipped, "reasons": m.reasons}
                for m in self.metrics
            ],
            "cases": [
                {"id": c.case_id, "repetition": c.repetition, "latencyMs": round(c.latency_ms, 2), "error": c.error,
                 "output": c.output, "toolCalls": c.trace.tool_calls(),
                 "usage": {"inputTokens": c.trace.usage.input_tokens, "outputTokens": c.trace.usage.output_tokens, "costUsd": c.trace.usage.cost_usd},
                 "scores": {m.name: {"score": m.scores[i].score, "passed": m.scores[i].passed, "explanation": m.scores[i].explanation}
                            for m in self.metrics if not m.skipped and i < len(m.scores)}}
                for i, c in enumerate(self.cases)
            ],
            "otel": otel_records(self),
        }


@dataclass
class EvalReport:
    suites: list[SuiteResult]

    @property
    def passed(self) -> bool:
        return all(s.passed for s in self.suites if s.gate)

    def to_dict(self) -> dict[str, Any]:
        return {"passed": self.passed, "suites": [s.to_dict() for s in self.suites]}


def otel_records(result: SuiteResult) -> list[dict[str, Any]]:
    """One record per metric and case with OpenTelemetry ``gen_ai.evaluation.*`` attribute names."""
    out = []
    for m in result.metrics:
        if m.skipped:
            continue
        for c, s in zip(result.cases, m.scores):
            rec = {"gen_ai.evaluation.name": m.name, "gen_ai.evaluation.score.value": s.score,
                   "gen_ai.evaluation.score.label": s.label or ("pass" if s.passed else "fail"),
                   "uaps.eval.suite": result.suite, "uaps.eval.case": c.case_id}
            if s.explanation:
                rec["gen_ai.evaluation.explanation"] = s.explanation
            out.append(rec)
    return out


class _Context:
    def __init__(self, evaluator: "Evaluator", output_schema: dict[str, Any] | None):
        self.evaluator = evaluator
        self.output_schema = output_schema

    async def judge(self, metric: Metric, run: CaseRun) -> Score:
        return await self.evaluator.judge(metric, run)


class Evaluator:
    def __init__(self, bundle: ProjectBundle, *, target: str = "reference", script: Script | None = None,
                 approvals: ApprovalHandler = deny_all, tool_overrides: OverrideMap | None = None,
                 environment: str | None = None, concurrency: int = 4):
        self.bundle = bundle
        self.adapter = get_adapter(target)
        self.script = script
        self.approvals = approvals
        self.overrides = tool_overrides
        self.environment = environment
        self.sem = asyncio.Semaphore(concurrency)
        self.plugins = runner_plugins()

    # ------------------------------------------------------------ running cases
    async def _run_case(self, target: str, case: dict[str, Any], fields: Any, rep: int, n: int) -> CaseRun:
        cr = CaseRun(case_id=str(case.get(fields.id, f"case-{n:03d}")), input=case.get(fields.input),
                     expected=case.get(fields.expected), context=case.get(fields.context), repetition=rep)
        async with self.sem:
            t0 = time.perf_counter()
            try:
                res = await self.adapter.arun(self.bundle, target, copy.deepcopy(cr.input), script=self.script, approvals=self.approvals,
                                              tool_overrides=self.overrides, environment=self.environment)
                cr.output, cr.trace = res.output, res.trace
            except (RunError, Exception) as e:  # a failing case is a result, not a crash
                cr.error = f"{type(e).__name__}: {e}"
            cr.latency_ms = (time.perf_counter() - t0) * 1000
        return cr

    async def judge(self, metric: Metric, run: CaseRun) -> Score:
        """Ask the judge model (metric.judge) to score the output against params.rubric, running on the same target."""
        from ..models import Agent as AgentModel

        name = f"eval-judge-{metric.name}"
        rubric = metric.params.get("rubric", "Is the output correct and complete?")
        doc = AgentModel.model_validate({
            "apiVersion": API_VERSION, "kind": "Agent", "metadata": {"name": name},
            "spec": {"role": "Evaluate an AI system's output against a rubric.",
                     "instructions": {"text": "You are a strict evaluator. Score the output from 0 to 1 against the rubric. "
                                              "Give a short explanation.\n\nRubric: " + rubric},
                     "model": metric.judge, "strategy": "single-turn", "output": JUDGE_SCHEMA},
        })
        judged = copy.copy(self.bundle)
        judged.agents = {**self.bundle.agents, name: Loaded(doc, self.bundle.root / "evals" / "judge.yaml", doc.to_doc())}
        payload = {"input": run.input, "output": run.output, "expected": run.expected, "context": run.context}
        try:
            res = await self.adapter.arun(judged, f"agent:{name}", payload, script=self.script, approvals=deny_all, environment=self.environment)
        except Exception as e:
            return Score(0.0, False, f"judge failed: {e}", label="error")
        score = float(res.output.get("score", 0))
        threshold = metric.params.get("passScore", metric.threshold.min if metric.threshold and metric.threshold.min is not None else 0.5)
        return Score(score, score >= threshold, str(res.output.get("explanation", "")))

    # ------------------------------------------------------------ one suite
    def output_schema(self, target: str) -> dict[str, Any] | None:
        r = Ref.parse(target)
        if r.kind == "agent" and r.name in self.bundle.agents:
            return self.bundle.agents[r.name].doc.spec.output
        if r.kind == "workflow" and r.name in self.bundle.workflows:
            o = self.bundle.workflows[r.name].doc.spec.output
            return o.schema_ if o else None
        if r.kind == "tool" and r.name in self.bundle.tools:
            return self.bundle.tools[r.name].doc.spec.output
        return None

    async def run_suite(self, le: Loaded[EvalSuite], baseline: Path | None = None) -> SuiteResult:
        s = le.doc.spec
        result = SuiteResult(suite=le.name, target=s.target, build_target=self.adapter.name, gate=s.gate, covers=list(s.covers))
        cases = load_dataset(le.folder / s.dataset.path, s.dataset.format)
        jobs = [self._run_case(s.target, c, s.dataset.fields, rep, n) for n, c in enumerate(cases, 1) for rep in range(1, s.repetitions + 1)]
        result.cases = list(await asyncio.gather(*jobs))
        ctx = _Context(self, self.output_schema(s.target))
        base = load_baseline(le, baseline)
        for m in s.metrics:
            mr = MetricResult(m.name, m.metric, m.category)
            fn = resolve(m, self.plugins)
            if fn is None:
                mr.skipped = f"the {m.runner} runner is not installed" if m.runner != "builtin" else f"unknown built-in metric {m.metric}"
                result.metrics.append(mr)
                continue
            batch = getattr(fn, "batch", None)  # plugins that score every case at once (promptfoo runs one process per metric)
            ok = [c for c in result.cases if not c.error]
            try:
                batch_scores = iter(await batch(m, ok, ctx)) if batch is not None and ok else iter(())
                for c in result.cases:
                    if c.error:
                        mr.scores.append(Score(0.0, False, c.error, label="error"))
                    elif batch is not None:
                        mr.scores.append(next(batch_scores))
                    else:
                        mr.scores.append(await fn(m, c, ctx))
            except MetricSkipped as e:
                mr.scores = []
                mr.skipped = str(e)
                result.metrics.append(mr)
                continue
            self._apply_threshold(m, mr, result, s.repetitions)
            if base is not None and s.regression and s.regression.max_drop is not None:
                prev = next((x for x in base.get("metrics", []) if x.get("name") == m.name and x.get("mean") is not None), None)
                if prev is not None and mr.mean is not None:
                    mr.baseline = prev["mean"]
                    if prev["mean"] - mr.mean > s.regression.max_drop:
                        mr.passed = False
                        mr.reasons.append(f"mean dropped from {prev['mean']:.3f} to {mr.mean:.3f} (max drop {s.regression.max_drop})")
            result.metrics.append(mr)
        self._apply_budgets(le, result)
        failed = [m for m in result.metrics if not m.passed and not m.skipped]
        if failed:
            result.passed = False
            result.reasons += [f"metric {m.name} failed: {'; '.join(m.reasons)}" for m in failed]
        if s.regression and s.regression.baseline and base is None:
            result.reasons.append(f"baseline {s.regression.baseline!r} not found; regression check skipped")
        return result

    @staticmethod
    def _apply_threshold(m: Metric, mr: MetricResult, result: SuiteResult, reps: int) -> None:
        if not mr.scores:
            return
        mr.mean = sum(x.score for x in mr.scores) / len(mr.scores)
        # pass^k: a case passes only if every repetition passed
        by_case: dict[str, bool] = {}
        for c, sc in zip(result.cases, mr.scores):
            by_case[c.case_id] = by_case.get(c.case_id, True) and sc.passed
        mr.pass_rate = sum(by_case.values()) / len(by_case)
        t = m.threshold
        if t is None:
            mr.passed = mr.pass_rate == 1.0
            if not mr.passed:
                mr.reasons.append(f"{mr.pass_rate:.0%} of cases passed (no threshold, so all must pass)")
            return
        if t.min is not None and mr.mean < t.min:
            mr.passed = False
            mr.reasons.append(f"mean {mr.mean:.3f} < min {t.min}")
        if t.max is not None and mr.mean > t.max:
            mr.passed = False
            mr.reasons.append(f"mean {mr.mean:.3f} > max {t.max}")
        if t.pass_rate is not None and mr.pass_rate < t.pass_rate:
            mr.passed = False
            mr.reasons.append(f"pass rate {mr.pass_rate:.0%} < {t.pass_rate:.0%}")

    @staticmethod
    def _apply_budgets(le: Loaded[EvalSuite], result: SuiteResult) -> None:
        b = le.doc.spec.budgets
        runs = [c for c in result.cases if not c.error]
        lat = sorted(c.latency_ms for c in result.cases)
        p95 = lat[max(0, math.ceil(0.95 * len(lat)) - 1)] if lat else 0.0
        n = len(runs) or 1
        measured = {
            "latencyMsP95": round(p95, 2),
            "inputTokensPerCase": sum(c.trace.usage.input_tokens for c in runs) / n,
            "outputTokensPerCase": sum(c.trace.usage.output_tokens for c in runs) / n,
            "costUsdPerCase": sum(c.trace.usage.cost_usd for c in runs) / n,
        }
        result.budgets = {"measured": measured, "limits": {}}
        if b is None:
            return
        for key, limit in (("latencyMsP95", b.latency_ms_p95), ("inputTokensPerCase", b.input_tokens_per_case),
                           ("outputTokensPerCase", b.output_tokens_per_case), ("costUsdPerCase", b.cost_usd_per_case)):
            if limit is None:
                continue
            result.budgets["limits"][key] = limit
            if measured[key] > limit:
                result.passed = False
                result.reasons.append(f"budget {key} exceeded: {measured[key]} > {limit}")


def load_baseline(le: Loaded[EvalSuite], override: Path | None) -> dict[str, Any] | None:
    """The baseline results: an explicit file, a path in the suite, or ``<git ref>`` of the stored results."""
    if override is not None:
        return json.loads(override.read_text()) if override.is_file() else None
    reg = le.doc.spec.regression
    if not reg or not reg.baseline:
        return None
    p = le.folder / reg.baseline
    if p.is_file():
        return json.loads(p.read_text())
    root = le.path
    while root.parent != root and not (root / "agent-project.yaml").is_file():
        root = root.parent
    rel = results_path(root, le.name).relative_to(root)
    try:
        out = subprocess.run(["git", "show", f"{reg.baseline}:{rel.as_posix()}"], cwd=root, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    try:
        return json.loads(out.stdout)
    except json.JSONDecodeError:
        return None


def results_path(root: Path, suite: str) -> Path:
    return root / ".uaps" / "results" / f"{suite}.json"


def evaluate(bundle: ProjectBundle, suites: list[str] | None = None, *, target: str = "reference", baseline: Path | None = None,
             **kw: Any) -> EvalReport:
    """Run eval suites (all, or the named ones) on a build target. Keyword arguments go to :class:`Evaluator`."""
    ev = Evaluator(bundle, target=target, **kw)
    chosen = [bundle.evals[n] for n in (suites or sorted(bundle.evals))]

    async def go() -> list[SuiteResult]:
        return [await ev.run_suite(le, baseline) for le in chosen]

    return EvalReport(asyncio.run(go()))


_ = (Agent, as_text)
