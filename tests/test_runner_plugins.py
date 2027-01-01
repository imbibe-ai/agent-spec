"""The promptfoo and ragas runner plugins."""
import asyncio
import os
import shutil

import pytest

from uaps.evaluation.metrics import CaseRun, resolve, runner_plugins
from uaps.evaluation.plugins import case_contexts, case_question, case_reference
from uaps.evaluation.plugins import promptfoo as pf
from uaps.models import Metric
from uaps.runtime.context import RunTrace


def _have_ragas():
    try:
        import ragas  # noqa: F401
        return True
    except ImportError:
        return False


def metric(name, **params):
    return Metric(name="m", category="correctness", metric=name, params=params)


def run(output, expected=None, case="c1", inp=None, context=None):
    return CaseRun(case_id=case, input=inp or {"question": "What is the capital of France?"}, expected=expected, context=context, output=output)


def test_both_runners_are_registered():
    plugins = runner_plugins()
    assert {"promptfoo", "ragas"} <= set(plugins)
    if shutil.which("npx"):
        assert resolve(metric("promptfoo/icontains", value="x"), plugins) is not None
    if _have_ragas():
        assert resolve(metric("ragas/faithfulness"), plugins) is not None
        assert resolve(metric("ragas/not-a-metric"), plugins) is None
    else:
        assert resolve(metric("ragas/faithfulness"), plugins) is None  # reported as skipped


def test_case_fields():
    trace = RunTrace()
    trace.add("tool.result", "tool:search-docs", result={"passages": [{"text": "Paris is the capital."}]})
    trace.add("tool.result", "tool:other", result="ignored")
    c = CaseRun(case_id="c", input={"question": "Q?"}, expected={"answer": "Paris"}, context=None, output={"answer": "Paris"}, trace=trace)
    assert case_question(c, None) == "Q?"
    assert case_reference(c, "answer") == "Paris"
    assert case_contexts(c, ["tool:search-docs"]) == ["Paris is the capital."]
    assert case_contexts(run("x", context=["a", "b"]), None) == ["a", "b"]


def test_promptfoo_config_uses_the_echo_provider_and_expected_values():
    m = metric("promptfoo/contains-any", value="$expected", path="answer")
    cfg = pf.config("contains-any", m, [run({"answer": "Paris"}, expected=["Paris", "paris"])])
    assert cfg["providers"] == ["echo"] and cfg["prompts"] == ["{{output}}"]
    t = cfg["tests"][0]
    assert t["vars"]["output"] == "Paris"
    assert t["assert"] == [{"type": "contains-any", "value": ["Paris", "paris"]}]


@pytest.mark.skipif(not shutil.which("npx") or os.environ.get("UAPS_SKIP_PROMPTFOO") == "1", reason="needs Node.js")
def test_promptfoo_grades_recorded_outputs():
    m = metric("promptfoo/icontains", value="paris")
    fn = resolve(m, runner_plugins())
    scores = asyncio.run(fn.batch(m, [run("The capital is Paris.", case="yes"), run("It is Lyon.", case="no")], None))
    assert [s.passed for s in scores] == [True, False]


def test_promptfoo_is_skipped_without_its_command(monkeypatch):
    monkeypatch.setenv("UAPS_PROMPTFOO", "definitely-not-a-promptfoo-binary")
    assert resolve(metric("promptfoo/icontains", value="x"), runner_plugins()) is None




@pytest.mark.skipif(not _have_ragas(), reason="needs ragas")
def test_ragas_non_llm_metrics_score_offline():
    plugins = runner_plugins()
    m = metric("ragas/exact-match")
    s = asyncio.run(resolve(m, plugins)(m, run("Paris", expected="Paris"), None))
    assert s.passed and s.score == pytest.approx(1.0)
    m2 = metric("ragas/exact-match")
    s2 = asyncio.run(resolve(m2, plugins)(m2, run("Lyon", expected="Paris"), None))
    assert not s2.passed


@pytest.mark.skipif(not _have_ragas(), reason="needs ragas")
def test_ragas_model_metrics_are_skipped_in_offline_runs():
    from types import SimpleNamespace

    from uaps.evaluation.metrics import MetricSkipped

    m = metric("ragas/faithfulness")
    ctx = SimpleNamespace(evaluator=SimpleNamespace(script=object(), bundle=None, environment=None))
    with pytest.raises(MetricSkipped):
        asyncio.run(resolve(m, runner_plugins())(m, run("Paris", context=["Paris is the capital."]), ctx))


@pytest.mark.skipif(not _have_ragas(), reason="needs ragas")
def test_ragas_llm_metric_without_a_judge_is_an_error():
    m = metric("ragas/faithfulness")
    s = asyncio.run(resolve(m, runner_plugins())(m, run("Paris", context=["Paris is the capital."]), None))
    assert not s.passed and "judge" in s.explanation


def test_ragas_missing_fields_are_reported(monkeypatch):
    if not _have_ragas():
        pytest.skip("needs ragas")
    m = metric("ragas/exact-match")
    s = asyncio.run(resolve(m, runner_plugins())(m, run("Paris"), None))  # no expected value
    assert not s.passed and "reference" in s.explanation
