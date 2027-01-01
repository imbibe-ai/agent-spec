"""Write evaluation results as JSON, JUnit XML and Markdown."""
from __future__ import annotations

import json
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from .runner import EvalReport, SuiteResult, results_path


def write_reports(report: EvalReport, root: Path, formats_by_suite: dict[str, list[str]], out_dir: Path | None = None) -> list[Path]:
    written = []
    for s in report.suites:
        base = (out_dir / f"{s.suite}.json") if out_dir else results_path(root, s.suite)
        base.parent.mkdir(parents=True, exist_ok=True)
        formats = set(formats_by_suite.get(s.suite, ["json"])) | {"json"}
        base.write_text(json.dumps(s.to_dict(), indent=2, default=str) + "\n", encoding="utf-8")
        written.append(base)
        if "junit" in formats:
            p = base.with_suffix(".junit.xml")
            p.write_text(junit(s), encoding="utf-8")
            written.append(p)
        if "markdown" in formats:
            p = base.with_suffix(".md")
            p.write_text(markdown(s), encoding="utf-8")
            written.append(p)
    return written


def junit(s: SuiteResult) -> str:
    tests, failures, skipped, body = 0, 0, 0, []
    for m in s.metrics:
        for c, sc in zip(s.cases, m.scores) if not m.skipped else []:
            tests += 1
            name = quoteattr(f"{m.name}[{c.case_id}#{c.repetition}]")
            if sc.passed:
                body.append(f"    <testcase classname={quoteattr(s.suite)} name={name} time=\"{c.latency_ms / 1000:.3f}\"/>")
            else:
                failures += 1
                body.append(f"    <testcase classname={quoteattr(s.suite)} name={name} time=\"{c.latency_ms / 1000:.3f}\">"
                            f"<failure message={quoteattr(sc.explanation[:500] or 'failed')}>{escape(str(sc.score))}</failure></testcase>")
        if m.skipped:
            tests += 1
            skipped += 1
            body.append(f"    <testcase classname={quoteattr(s.suite)} name={quoteattr(m.name)}><skipped message={quoteattr(m.skipped)}/></testcase>")
    for r in s.reasons:
        if r.startswith("budget"):
            tests += 1
            failures += 1
            body.append(f"    <testcase classname={quoteattr(s.suite)} name=\"budgets\"><failure message={quoteattr(r)}/></testcase>")
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<testsuites>\n  <testsuite name={quoteattr(s.suite)} tests="{tests}" '
            f'failures="{failures}" skipped="{skipped}">\n' + "\n".join(body) + "\n  </testsuite>\n</testsuites>\n")


def markdown(s: SuiteResult) -> str:
    lines = [f"## {s.suite}: {'passed' if s.passed else 'failed'}", "",
             f"Target `{s.target}` on `{s.build_target}`, {len(s.cases)} run(s). Covers: {', '.join(s.covers) or 'none'}.", "",
             "| Metric | Category | Mean | Pass rate | Result |", "|---|---|---|---|---|"]
    for m in s.metrics:
        res = f"skipped ({m.skipped})" if m.skipped else ("pass" if m.passed else "fail: " + "; ".join(m.reasons))
        mean = "" if m.mean is None else f"{m.mean:.3f}"
        rate = "" if m.pass_rate is None else f"{m.pass_rate:.0%}"
        lines.append(f"| {m.name} | {m.category} | {mean} | {rate} | {res} |")
    meas = s.budgets.get("measured", {})
    lims = s.budgets.get("limits", {})
    lines += ["", "| Budget | Measured | Limit |", "|---|---|---|"]
    for k, v in meas.items():
        lines.append(f"| {k} | {v} | {lims.get(k, '')} |")
    if s.reasons:
        lines += ["", *[f"- {r}" for r in s.reasons]]
    return "\n".join(lines) + "\n"
