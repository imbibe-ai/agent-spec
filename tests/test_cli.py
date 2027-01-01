import json

import pytest
from typer.testing import CliRunner

import agent_spec
from agent_spec.cli import app

from conftest import RESEARCH

runner = CliRunner()


def run(*args, cwd=None):
    import os

    old = os.getcwd()
    if cwd:
        os.chdir(cwd)
    try:
        return runner.invoke(app, list(args), catch_exceptions=False)
    finally:
        os.chdir(old)


def test_version():
    r = run("--version")
    assert r.exit_code == 0 and agent_spec.__version__ in r.output


def test_init_then_validate(tmp_path):
    r = run("init", "demo", "--dir", str(tmp_path / "demo"))
    assert r.exit_code == 0, r.output
    for f in ("agent-project.yaml", "AGENTS.md", "specs/constitution.md", "specs/001-first-feature/spec.md",
              "agents/assistant/agent.yaml", "evals/smoke/eval.yaml", ".gitignore"):
        assert (tmp_path / "demo" / f).is_file(), f
    report = agent_spec.validate(tmp_path / "demo")
    assert report.ok and not report.warnings, [d.format() for d in report.diagnostics]


def test_every_add_command_keeps_the_project_valid(tmp_path):
    root = tmp_path / "demo"
    run("init", "demo", "--dir", str(root))
    steps = [
        ("add-agent", "researcher", "--role", "Find papers on a topic."),
        ("add-tool", "web-search", "--side-effects", "read", "--agent", "researcher"),
        ("add-tool", "send-email", "--side-effects", "external", "--agent", "researcher"),
        ("add-skill", "summarise", "--agent", "researcher", "--description", "Summarise: keep it short."),
        ("add-workflow", "pipeline", "--agents", "researcher,assistant", "--approval"),
        ("add-workflow", "empty"),
        ("add-eval", "pipeline-quality", "--target", "workflow:pipeline", "--covers", "REQ-002"),
        ("new-spec", "citation export"),
    ]
    for args in steps:
        r = run(*args, cwd=root)
        assert r.exit_code == 0, (args, r.output)
        report = agent_spec.validate(root)
        assert report.ok, (args, [d.format(root) for d in report.errors])
    b = agent_spec.load_project(root)
    assert [t.ref for t in b.agents["researcher"].doc.spec.tool_bindings()] == ["tool:web-search", "tool:send-email"]
    assert b.tools["send-email"].doc.spec.approval == "always"
    assert [s.id for s in b.workflows["pipeline"].doc.spec.steps] == ["researcher", "approve", "assistant"]
    assert (root / "specs" / "002-citation-export" / "tasks.md").is_file()


def test_add_refuses_to_overwrite(tmp_path):
    root = tmp_path / "demo"
    run("init", "demo", "--dir", str(root))
    r = run("add-agent", "assistant", cwd=root)
    assert r.exit_code == 1 and "already exists" in r.output


@pytest.mark.parametrize("bad", ["Bad_Name", "x-", "a--b"])
def test_bad_names_are_rejected(tmp_path, bad):
    root = tmp_path / "demo"
    run("init", "demo", "--dir", str(root))
    r = run("add-agent", bad, cwd=root)
    assert r.exit_code == 1 and "not valid" in r.output


def test_workflow_with_unknown_agent_fails(tmp_path):
    root = tmp_path / "demo"
    run("init", "demo", "--dir", str(root))
    r = run("add-workflow", "w", "--agents", "ghost", cwd=root)
    assert r.exit_code == 1 and "does not exist" in r.output


def test_validate_text_and_json():
    r = run("validate", str(RESEARCH))
    assert r.exit_code == 0 and "AS404" in r.output and "is valid" in r.output
    r = run("validate", str(RESEARCH), "--format", "json")
    data = json.loads(r.output)
    assert data["ok"] is True and data["warnings"] == 1
    r = run("validate", str(RESEARCH), "--strict")
    assert r.exit_code == 1


def test_validate_reports_errors(project):
    project.edit("agents/researcher/agent.yaml", lambda d: d["spec"].update(model="model:missing"))
    r = run("validate", str(project.root))
    assert r.exit_code == 1 and "AS201" in r.output


def test_validate_outside_a_project(tmp_path):
    r = run("validate", cwd=tmp_path)
    assert r.exit_code == 2


def test_status(tmp_path):
    root = tmp_path / "demo"
    run("init", "demo", "--dir", str(root))
    r = run("status", cwd=root)
    assert r.exit_code == 0
    assert "001-first-feature: next stage plan" in r.output  # no open questions in the fresh template
    assert "covered by evals 1/5" in r.output


def test_lifecycle_stages(tmp_path):
    from agent_spec.lifecycle import status

    root = tmp_path / "demo"
    run("init", "demo", "--dir", str(root))
    spec = root / "specs" / "001-first-feature"
    (spec / "spec.md").write_text((spec / "spec.md").read_text() + "\n[NEEDS CLARIFICATION: which users?]\n")
    assert status(agent_spec.load_project(root)).features[0].stage == "clarify"


def test_explain_and_schema(tmp_path):
    assert "upstream" in run("explain", "as304").output
    assert run("explain", "AS999").exit_code == 1
    r = run("schema", "show", "agent")
    assert json.loads(r.output)["title"].startswith("Agent Spec Agent")
    r = run("schema", "export", str(tmp_path / "out"))
    assert (tmp_path / "out" / "workflow.schema.json").is_file()
