import json

import pytest

import agent_spec
from agent_spec.adapters import FEATURES, BuildError, Support, all_adapters, get_adapter, registry
from agent_spec.adapters.portability import features_used, matrix_markdown

from conftest import ROOT, RESEARCH

TARGETS = ["langgraph", "openai-agents", "crewai", "google-adk"]


def test_registry_has_the_four_targets():
    assert set(TARGETS) <= set(registry())
    with pytest.raises(KeyError):
        get_adapter("nope")


@pytest.mark.parametrize("name", TARGETS)
def test_support_tables_cover_every_feature(name):
    a = get_adapter(name)
    assert set(a.support) <= set(FEATURES)
    for f, s in a.support.items():
        if s in (Support.EMULATED, Support.NOT_ENFORCED) and f not in a.notes and f not in ("limits.timeout", "tool.http", "workflow.parallel",
                                                                                           "workflow.subworkflow", "workflow.tool-step", "workflow.error-policy",
                                                                                           "workflow.conditional", "workflow.loop"):
            pytest.fail(f"{name}: {f} is {s.value} but has no note explaining how")


def test_portability_doc_is_current():
    doc = (ROOT / "docs" / "portability.md").read_text()
    assert matrix_markdown(all_adapters()) in doc, "regenerate with: agent-spec portability --markdown"


def test_features_used_by_the_example():
    used = features_used(agent_spec.load_project(RESEARCH))
    assert {"agent.handoffs", "agent.skills", "agent.tools.mcp", "workflow.human", "workflow.error-policy"} <= set(used)


@pytest.mark.parametrize("name", TARGETS)
def test_unsupported_feature_fails_the_build(project, name, tmp_path):
    project.edit("agents/writer/agent.yaml", lambda d: d["spec"].update(memory={"longTerm": {"enabled": True, "scope": "user"}}))
    b = agent_spec.load_project(project.root)
    assert "AS700" in get_adapter(name).check(b).codes()
    with pytest.raises(BuildError) as e:
        get_adapter(name).build(b, tmp_path / "out")
    assert "agent.memory.long-term" in str(e.value)


@pytest.mark.parametrize("name", TARGETS)
def test_build_writes_a_runnable_folder(project, name):
    b = agent_spec.load_project(project.root)
    result = get_adapter(name).build(b)
    out = result.out_dir
    assert out == project.root / "build" / name
    for f in ("app.py", "requirements.txt", "Dockerfile", "build-report.json", "BUILD_REPORT.md", "project/agent-project.yaml"):
        assert (out / f).exists(), f
    assert not (out / "project" / "build").exists()
    report = json.loads((out / "build-report.json").read_text())
    assert report["target"] == name and report["entrypoint"] == "workflow:research-pipeline"
    assert {n["feature"] for n in report["notEnforced"]} >= {"permissions.network"}
    codes = result.diagnostics.codes()
    assert "AS702" in codes and "AS701" in codes
    if name not in ("langgraph", "openai-agents"):
        assert "AS703" in codes  # not in the example's targets list
    compile((out / "app.py").read_text(), "app.py", "exec")
    # the copied project is itself valid
    assert agent_spec.validate(out / "project").ok


def test_build_of_an_invalid_project_fails(project, tmp_path):
    project.edit("agents/researcher/agent.yaml", lambda d: d["spec"].update(model="model:ghost"))
    with pytest.raises(BuildError):
        get_adapter("langgraph").build(agent_spec.load_project(project.root), tmp_path / "o")


def test_cli_build_and_targets(project):
    from typer.testing import CliRunner

    from agent_spec.cli import app

    r = CliRunner().invoke(app, ["build", "--target", "langgraph", "--project", str(project.root)])
    assert r.exit_code == 0, r.output
    assert (project.root / "build" / "langgraph" / "app.py").is_file()
    r = CliRunner().invoke(app, ["targets"])
    assert "openai-agents" in r.output
    r = CliRunner().invoke(app, ["validate", str(project.root), "--target", "crewai", "-v"])
    assert "AS701" in r.output
    r = CliRunner().invoke(app, ["portability"])
    assert "workflow.human" in r.output
