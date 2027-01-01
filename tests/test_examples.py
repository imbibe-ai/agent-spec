"""Every example validates, builds for every target it lists, and passes its eval suites offline on every installed target."""
import importlib.util
from pathlib import Path

import pytest

import agent_spec
from agent_spec.adapters import get_adapter
from agent_spec.evaluation import evaluate

from conftest import EXAMPLES

PROJECTS = sorted(p for p in EXAMPLES.iterdir() if (p / "agent-project.yaml").is_file())
TARGETS = ["reference", "langgraph", "openai-agents", "crewai", "google-adk"]


def fixtures_for(project: Path):
    files = sorted(project.glob("evals/*/fixtures.py"))
    assert files, f"{project.name} has no offline fixtures"
    spec = importlib.util.spec_from_file_location(f"fx_{project.name}", files[0])
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_there_are_three_examples():
    assert {p.name for p in PROJECTS} >= {"research-assistant", "docs-qa", "refund-approvals"}


@pytest.mark.parametrize("project", PROJECTS, ids=[p.name for p in PROJECTS])
def test_example_is_valid_and_documented(project):
    report = agent_spec.validate(project)
    assert report.ok, [d.format(project) for d in report.errors]
    for f in ("README.md", "AGENTS.md", "specs/constitution.md"):
        assert (project / f).is_file(), f
    assert agent_spec.load_project(project).evals, "every example has an eval suite"


@pytest.mark.parametrize("project", PROJECTS, ids=[p.name for p in PROJECTS])
def test_example_builds_for_its_targets(project, tmp_path):
    b = agent_spec.load_project(project)
    for t in b.project.spec.targets:
        result = get_adapter(t).build(b, tmp_path / t)
        assert (result.out_dir / "app.py").is_file()


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("project", PROJECTS, ids=[p.name for p in PROJECTS])
def test_example_evals_pass_offline(project, target):
    adapter = get_adapter(target)
    if not adapter.available():
        pytest.skip(f"{adapter.title} is not installed")
    fx = fixtures_for(project)
    kw = {"script": fx.script()}
    if hasattr(fx, "TOOL_OVERRIDES"):
        kw["tool_overrides"] = fx.TOOL_OVERRIDES
    if hasattr(fx, "approvals"):
        kw["approvals"] = fx.approvals()
    rep = evaluate(agent_spec.load_project(project), target=target, **kw)
    failed = {s.suite: s.reasons for s in rep.suites if not s.passed}
    assert rep.passed, failed
    for s in rep.suites:
        assert not [c.error for c in s.cases if c.error], [c.error for c in s.cases if c.error]


def test_refund_desk_asks_the_right_people():
    project = EXAMPLES / "refund-approvals"
    fx = fixtures_for(project)
    approvals = fx.approvals()
    b = agent_spec.load_project(project)
    res = get_adapter("reference").run(b, None, {"message": "ORD-1002 is the wrong size"}, script=fx.script(), approvals=approvals,
                                       tool_overrides=fx.TOOL_OVERRIDES)
    assert [r.name for r in approvals.requests] == ["manager-review", "tool:issue-refund"]
    assert res.output["refundId"] == "re_1002"
    approvals = fx.approvals()
    get_adapter("reference").run(b, None, {"message": "ORD-1001 broke"}, script=fx.script(), approvals=approvals, tool_overrides=fx.TOOL_OVERRIDES)
    assert [r.name for r in approvals.requests] == ["tool:issue-refund"]  # small refund: no manager


def test_docs_qa_retriever():
    import sys

    sys.path.insert(0, str(EXAMPLES / "docs-qa" / "src" / "tools"))
    import retrieval

    top = retrieval.search_docs("Where does Orbit read its configuration from?")["passages"][0]
    assert top["source"] == "config.md#1"
