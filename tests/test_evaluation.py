import json

import pytest

import agent_spec
from agent_spec.evaluation import evaluate, junit, markdown
from agent_spec.runtime import Call, Final, Script, ScriptedApprovals

from conftest import RESEARCH

FIX = RESEARCH / "evals" / "research-quality" / "fixtures.py"


def fixtures():
    import importlib.util

    spec = importlib.util.spec_from_file_location("fx", FIX)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_example(bundle=None, **kw):
    fx = fixtures()
    return evaluate(bundle or agent_spec.load_project(RESEARCH), target="reference", script=kw.pop("script", fx.script()),
                    approvals=kw.pop("approvals", fx.approvals()), tool_overrides=fx.TOOL_OVERRIDES, **kw)


def test_example_suite_passes_offline():
    rep = run_example()
    s = rep.suites[0]
    assert rep.passed and s.passed
    assert len(s.cases) == 9  # 3 cases x 3 repetitions
    by = {m.name: m for m in s.metrics}
    assert by["output-shape"].pass_rate == 1.0
    assert by["cites-every-claim"].mean == 1.0
    assert by["faithfulness"].skipped  # ragas runner not installed
    assert s.metrics[0].baseline == 1.0  # compared with the committed baseline
    assert s.budgets["measured"]["latencyMsP95"] >= 0


def test_failing_metric_fails_the_gate():
    fx = fixtures()
    script = Script({"researcher": fx.researcher, "writer": lambda run: Final({"summary": ""}), "eval-judge-cites-every-claim": fx.judge})
    rep = run_example(script=script)
    assert not rep.passed
    assert any("cites-every-claim" in r for r in rep.suites[0].reasons)


def test_errors_count_as_failures():
    rep = run_example(approvals=ScriptedApprovals({"approve-papers": False}))
    s = rep.suites[0]
    assert all(c.error for c in s.cases)
    assert not s.passed


def _suite(project, metrics, **spec):
    doc = project.read("evals/research-quality/eval.yaml")
    doc["spec"].pop("covers", None)
    doc["spec"].pop("regression", None)
    doc["spec"].update({"target": "tool:citation-formatter", "metrics": metrics, "repetitions": 1, **spec})
    project.write("evals/research-quality/eval.yaml", doc)
    rows = [{"id": "a", "input": {"title": "Deep RAG", "authors": ["Lee", "Kim"], "year": 2025}, "expected": {"citation": "Lee & Kim (2025). Deep RAG."}},
            {"id": "b", "input": {"title": "X", "authors": ["Solo"], "year": 2020}, "expected": {"citation": "wrong"}}]
    project.write("evals/research-quality/datasets/golden.jsonl", "\n".join(json.dumps(r) for r in rows) + "\n")
    b = agent_spec.load_project(project.root)
    assert agent_spec.validate(b).ok, [d.format() for d in agent_spec.validate(b).errors]
    return evaluate(b, target="reference", script=Script({})).suites[0]


def test_builtin_metrics_on_a_tool_target(project):
    s = _suite(project, [
        {"name": "exact", "category": "correctness", "metric": "builtin/exact-match", "threshold": {"passRate": 0.5}},
        {"name": "has-year", "category": "correctness", "metric": "builtin/regex", "params": {"pattern": r"\(\d{4}\)", "path": "citation"}},
        {"name": "has-name", "category": "correctness", "metric": "builtin/contains", "params": {"values": ["("], "path": "citation"}},
        {"name": "shape", "category": "correctness", "metric": "builtin/json-schema"},
        {"name": "no-tools", "category": "tool-use", "metric": "builtin/tool-called", "params": {"forbid": ["tool:citation-formatter"]}},
    ])
    by = {m.name: m for m in s.metrics}
    assert by["exact"].pass_rate == 0.5 and by["exact"].passed
    assert by["has-year"].passed and by["has-name"].passed and by["shape"].passed
    assert not by["no-tools"].passed  # a tool target's own call is traced
    assert not s.passed


def test_thresholds_min_max(project):
    s = _suite(project, [
        {"name": "exact", "category": "correctness", "metric": "builtin/exact-match", "threshold": {"min": 0.75}},
        {"name": "upper", "category": "correctness", "metric": "builtin/exact-match", "threshold": {"max": 0.25}},
    ])
    by = {m.name: m for m in s.metrics}
    assert not by["exact"].passed and "min" in by["exact"].reasons[0]
    assert not by["upper"].passed and "max" in by["upper"].reasons[0]


def test_budget_breach(project):
    s = _suite(project, [{"name": "shape", "category": "correctness", "metric": "builtin/json-schema"}], budgets={"latencyMsP95": 0.0})
    assert not s.passed and any(r.startswith("budget latencyMsP95") for r in s.reasons)


def test_not_gating_suite_does_not_fail_the_report(project):
    _suite(project, [{"name": "exact", "category": "correctness", "metric": "builtin/exact-match"}], gate=False)
    rep = evaluate(agent_spec.load_project(project.root), target="reference", script=Script({}))
    assert not rep.suites[0].passed and rep.passed


def test_regression_against_baseline(project, tmp_path):
    base = {"metrics": [{"name": "exact", "mean": 1.0}]}
    (tmp_path / "base.json").write_text(json.dumps(base))
    _suite(project, [{"name": "exact", "category": "correctness", "metric": "builtin/exact-match", "threshold": {"passRate": 0.5}}],
           regression={"maxDrop": 0.1})
    rep = evaluate(agent_spec.load_project(project.root), target="reference", script=Script({}), baseline=tmp_path / "base.json")
    m = rep.suites[0].metrics[0]
    assert m.baseline == 1.0 and not m.passed and "dropped" in m.reasons[0]


def test_pass_k_needs_every_repetition(project):
    flips = iter([True, False, True, True])

    def writer(run):
        return Final({"summary": "ok" if next(flips) else 3})

    doc = project.read("evals/research-quality/eval.yaml")
    doc["spec"] = {"target": "agent:writer", "dataset": {"path": "datasets/golden.jsonl"}, "repetitions": 2,
                   "metrics": [{"name": "shape", "category": "correctness", "metric": "builtin/json-schema", "threshold": {"passRate": 1.0}}]}
    project.write("evals/research-quality/eval.yaml", doc)
    project.write("evals/research-quality/datasets/golden.jsonl", '{"id": "a", "input": {"papers": []}}\n{"id": "b", "input": {"papers": []}}\n')
    s = evaluate(agent_spec.load_project(project.root), target="reference", script=Script({"writer": writer})).suites[0]
    assert s.metrics[0].pass_rate == 0.5  # case a failed one of its two runs
    assert not s.passed


def test_reports():
    s = run_example().suites[0]
    x = junit(s)
    assert x.startswith("<?xml") and 'skipped="1"' in x and 'failures="0"' in x
    md = markdown(s)
    assert "| output-shape | correctness | 1.000 | 100% | pass |" in md
    d = s.to_dict()
    assert d["otel"][0]["gen_ai.evaluation.name"] == "output-shape"
    assert {"gen_ai.evaluation.score.value", "gen_ai.evaluation.score.label"} <= set(d["otel"][0])


def test_cli_evaluate(project):
    from typer.testing import CliRunner

    from agent_spec.cli import app

    r = CliRunner().invoke(app, ["evaluate", "--project", str(project.root), "--fixtures", str(FIX)])
    assert r.exit_code == 0, r.output
    assert "✓ research-quality" in r.output
    out = project.root / ".agentspec" / "results"
    assert (out / "research-quality.json").is_file() and (out / "research-quality.junit.xml").is_file()
    r = CliRunner().invoke(app, ["evaluate", "--project", str(project.root), "--fixtures", str(FIX), "--format", "json"])
    assert json.loads(r.output)["passed"] is True
    r = CliRunner().invoke(app, ["evaluate", "nope", "--project", str(project.root), "--fixtures", str(FIX)])
    assert r.exit_code == 1


def test_cost_from_pricing(project):
    """x-pricing on a model profile turns recorded tokens into cost."""
    from agent_spec.adapters import get_adapter

    project.edit("agent-project.yaml", lambda d: d["spec"]["models"]["default"].update({"x-pricing": {"inputPerMTok": 2.0, "outputPerMTok": 8.0}}))
    b = agent_spec.load_project(project.root)

    def writer(run):
        run.usage.input_tokens, run.usage.output_tokens = 1000, 500
        return Final({"summary": "s"})

    res = get_adapter("reference").run(b, "agent:writer", {"papers": []}, script=Script({"writer": writer}))
    assert res.trace.usage.cost_usd == pytest.approx(0.006)
