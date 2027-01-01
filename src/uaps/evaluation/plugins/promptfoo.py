"""``promptfoo/<assertion>``: grade recorded outputs with promptfoo's assertions (needs Node.js).

UAPS runs the target itself, then hands every case's output to promptfoo with
its ``echo`` provider, so promptfoo only grades and never calls the agent. The
metric name is a promptfoo assertion type (``contains-any``, ``icontains``,
``regex``, ``is-json``, ``javascript``, ``similar``, ``llm-rubric``,
``model-graded-closedqa`` and the rest). ``params`` become the assertion's
fields (``value``, ``threshold``, ``provider``, ``rubricPrompt``...);
``params.path`` picks part of the output, and a ``value`` of ``$expected`` is
replaced by the case's expected value.

The command is ``npx -y promptfoo@0`` unless ``UAPS_PROMPTFOO`` names another
(for example ``promptfoo`` when it is installed globally). promptfoo's
telemetry and update checks are turned off for these runs.
"""
from __future__ import annotations

import asyncio
import json
import os
import shlex
import shutil
import tempfile
from pathlib import Path
from typing import Any

import yaml

from ...models import Metric
from ..metrics import CaseRun, MetricContext, MetricFn, Score
from . import case_response

DEFAULT_COMMAND = "npx -y promptfoo@0"
RESERVED = {"path", "passScore"}


class PromptfooRunner:
    name = "promptfoo"

    def metrics(self) -> dict[str, MetricFn]:
        cmd = shlex.split(os.environ.get("UAPS_PROMPTFOO", DEFAULT_COMMAND))
        if not cmd or shutil.which(cmd[0]) is None:  # no Node.js: the runner reports promptfoo metrics as skipped
            return {}
        return _AnyAssertion()  # type: ignore[return-value]


class _AnyAssertion(dict):
    """Every promptfoo assertion type is a metric; promptfoo reports unknown ones."""

    def get(self, key: str, default: Any = None) -> MetricFn:  # type: ignore[override]
        return _metric(key)

    def __contains__(self, key: object) -> bool:
        return isinstance(key, str)


def _metric(assertion_type: str) -> MetricFn:
    async def one(m: Metric, run: CaseRun, ctx: MetricContext) -> Score:
        return (await grade(assertion_type, m, [run]))[0]

    async def batch(m: Metric, runs: list[CaseRun], ctx: MetricContext) -> list[Score]:
        return await grade(assertion_type, m, runs)

    one.batch = batch  # type: ignore[attr-defined]
    return one


def assertion(assertion_type: str, m: Metric, run: CaseRun) -> dict[str, Any]:
    a: dict[str, Any] = {"type": assertion_type}
    for k, v in m.params.items():
        if k in RESERVED:
            continue
        a[k] = run.expected if v == "$expected" else v
    return a


def config(assertion_type: str, m: Metric, runs: list[CaseRun]) -> dict[str, Any]:
    return {
        "description": f"uaps {m.name}",
        "prompts": ["{{output}}"],
        "providers": ["echo"],
        "tests": [{"description": r.case_id, "vars": {"output": case_response(r, m.params.get("path"))},
                   "assert": [assertion(assertion_type, m, r)]} for r in runs],
    }


async def grade(assertion_type: str, m: Metric, runs: list[CaseRun]) -> list[Score]:
    cmd = shlex.split(os.environ.get("UAPS_PROMPTFOO", DEFAULT_COMMAND))
    with tempfile.TemporaryDirectory(prefix="uaps-promptfoo-") as d:
        cfg, out = Path(d) / "promptfooconfig.yaml", Path(d) / "results.json"
        cfg.write_text(yaml.safe_dump(config(assertion_type, m, runs), sort_keys=False), encoding="utf-8")
        env = {**os.environ, "PROMPTFOO_DISABLE_TELEMETRY": "1", "PROMPTFOO_DISABLE_UPDATE": "1", "PROMPTFOO_DISABLE_SHARING": "1"}
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd, "eval", "-c", str(cfg), "-o", str(out), "--no-cache", "--no-progress-bar", "--no-table",
                cwd=d, env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        except FileNotFoundError:
            return [Score(0.0, False, f"{cmd[0]} not found: install Node.js, or set UAPS_PROMPTFOO", label="error") for _ in runs]
        log, _ = await asyncio.wait_for(proc.communicate(), timeout=float(os.environ.get("UAPS_PROMPTFOO_TIMEOUT", "600")))
        if not out.is_file():
            tail = log.decode(errors="replace").strip().splitlines()[-5:]
            return [Score(0.0, False, "promptfoo produced no results: " + " | ".join(tail), label="error") for _ in runs]
        data = json.loads(out.read_text(encoding="utf-8"))
    by_case = {r.get("testCase", {}).get("description") or r.get("vars", {}).get("__case"): r for r in data["results"]["results"]}
    threshold = m.params.get("passScore")
    scores = []
    for run in runs:
        r = by_case.get(run.case_id)
        if r is None:
            scores.append(Score(0.0, False, "promptfoo returned no result for this case", label="error"))
            continue
        g = r.get("gradingResult") or {}
        score = float(g.get("score", r.get("score", 0.0)) or 0.0)
        passed = bool(g.get("pass", r.get("success"))) if threshold is None else score >= float(threshold)
        scores.append(Score(score, passed, str(g.get("reason") or r.get("error") or "")[:500]))
    return scores
