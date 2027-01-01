import pytest

import agent_spec
from agent_spec.adapters import get_adapter
from agent_spec.conformance import SCENARIOS, project_path, run_conformance, run_scenario

TARGETS = ["reference", "langgraph", "openai-agents", "crewai", "google-adk"]


def test_conformance_project_is_valid():
    report = agent_spec.validate(project_path())
    assert report.ok and not report.warnings, [d.format() for d in report.diagnostics]


def test_scenario_names_are_unique():
    names = [s.name for s in SCENARIOS]
    assert len(names) == len(set(names)) >= 25


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("scenario", SCENARIOS, ids=[s.name for s in SCENARIOS])
def test_scenario(target, scenario):
    adapter = get_adapter(target)
    if not adapter.available():
        pytest.skip(f"{adapter.title} is not installed")
    result = run_scenario(adapter, agent_spec.load_project(project_path()), scenario)
    assert result.passed, result.problems


def test_report_api():
    rep = run_conformance("reference")
    assert rep.passed and rep.failures() == {}


def test_cli():
    from typer.testing import CliRunner

    from agent_spec.cli import app

    r = CliRunner().invoke(app, ["conformance", "--target", "reference"])
    assert r.exit_code == 0 and "scenarios passed" in r.output
