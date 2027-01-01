"""Export to and import from Oracle's Open Agent Specification (Agent Spec)."""
import json
import shutil
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

import uaps
from uaps.cli import app
from uaps.oracle import export_project, import_components, read_components, write_export

HERE = Path(__file__).parent
FIXTURES = HERE / "fixtures" / "oracle"
CONFORMANCE = Path(uaps.__file__).parent / "conformance" / "project"
EXAMPLE = HERE.parent / "examples" / "research-assistant"


def _docs(bundle):
    return {f"{g}/{n}": yaml.safe_load(l.path.read_text()) for g in ("agents", "tools", "workflows") for n, l in getattr(bundle, g).items()}


@pytest.mark.parametrize("src", [EXAMPLE, CONFORMANCE], ids=["research-assistant", "conformance"])
def test_round_trip_restores_the_documents(src, tmp_path):
    b = uaps.load_project(src)
    ex = export_project(b)
    dest = tmp_path / "rt"
    dest.mkdir()
    shutil.copy(src / "agent-project.yaml", dest / "agent-project.yaml")
    import_components(list(ex.files.values()), dest)
    b2 = uaps.load_project(dest)
    assert _docs(b2) == _docs(b)
    for la in b.agents.values():
        assert b2.instructions_text(b2.agents[la.name]) == b.instructions_text(la)


def test_export_maps_the_research_assistant(project, tmp_path):
    out, ex = write_export(uaps.load_project(project.root), tmp_path / "oas")
    assert sorted(ex.files) == ["agents/researcher.json", "agents/writer.json", "flows/research-pipeline.json"]
    researcher = ex.files["agents/researcher.json"]
    assert researcher["component_type"] == "Swarm" and researcher["agentspec_version"] == "25.4.2"  # it hands off to writer
    flow = ex.files["flows/research-pipeline.json"]
    kinds = [flow["$referenced_components"][n["$component_ref"]]["component_type"] for n in flow["nodes"]]
    assert kinds == ["StartNode", "AgentNode", "InputMessageNode", "AgentNode", "EndNode"]
    edges = {(e["source_output"], e["destination_input"]) for e in flow["data_flow_connections"]}
    assert ("topic", "topic") in edges and ("papers", "papers") in edges and ("summary", "summary") in edges  # state.papers followed to its writer
    report = json.loads((out / "export-report.json").read_text())
    assert report["entrypoint"] == "flows/research-pipeline.json"
    assert {n["feature"] for n in report["notExported"]} >= {"guardrails", "on_error", "human.approve"}
    text = json.dumps(ex.files)
    assert "OPENAI_API_KEY" not in text and "api_key" not in text  # secrets are never written


def test_agent_inputs_become_prompt_placeholders(project):
    ex = export_project(uaps.load_project(project.root))
    writer = ex.files["agents/writer.json"]
    assert "{{papers}}" in writer["system_prompt"]
    assert writer["metadata"]["uaps"]["inputAppendix"] in writer["system_prompt"]


def test_import_oracle_sdk_fixtures(tmp_path):
    files, notes = import_components(read_components(FIXTURES), tmp_path / "imp", name="imported")
    b = uaps.load_project(tmp_path / "imp")
    assert not uaps.validate(b).diagnostics.errors
    assert set(b.agents) == {"researcher", "writer"}
    assert b.agents["researcher"].doc.spec.handoffs == ["agent:writer"]
    assert b.agents["writer"].doc.spec.a2a_handoffs() == ["https://review.example.com/.well-known/agent-card.json"]
    assert b.project.spec.models["local"].provider == "ollama"
    assert b.project.spec.mcp_server("arxiv").allow_tools == ["search_papers"]
    assert b.tools["weather"].doc.spec.implementation.http.url == "https://api.example.com/weather?q={city}"
    assert b.tools["save-note"].doc.spec.effective_approval == "always"
    steps = [s.id for s in b.workflows["research-flow"].doc.spec.steps]
    assert steps == ["research", "check", "write", "save"]
    assert any("stub" in n for n in notes)


def test_cli_export_build_and_import(project, tmp_path):
    r = CliRunner().invoke(app, ["export", "oracle-agentspec", "--project", str(project.root), "--out", str(tmp_path / "e")])
    assert r.exit_code == 0, r.output
    r = CliRunner().invoke(app, ["build", "--target", "oracle-agentspec", "--project", str(project.root)])
    assert r.exit_code == 0 and (project.root / "build/oracle-agentspec/EXPORT_REPORT.md").is_file(), r.output
    r = CliRunner().invoke(app, ["import", "oracle-agentspec", str(FIXTURES), "--into", str(tmp_path / "i")])
    assert r.exit_code == 0 and (tmp_path / "i/agent-project.yaml").is_file(), r.output


# ---- checked against Oracle's own SDK when it is installed (the `oracle` CI job)

def _load_all(folder):
    pytest.importorskip("pyagentspec")
    from pyagentspec import AgentSpecDeserializer

    loaded = {}
    for p in sorted(folder.rglob("*.json")):
        if p.name != "export-report.json":
            loaded[p.name] = type(AgentSpecDeserializer().from_json(p.read_text())).__name__
    return loaded


@pytest.mark.parametrize("src", [EXAMPLE, CONFORMANCE], ids=["research-assistant", "conformance"])
def test_exports_load_in_pyagentspec(src, tmp_path):
    out, ex = write_export(uaps.load_project(src), tmp_path / "oas")
    loaded = _load_all(out)
    assert len(loaded) == len(ex.files)


def test_imported_fixture_exports_back_to_valid_agent_spec(tmp_path):
    import_components(read_components(FIXTURES), tmp_path / "imp")
    out, _ = write_export(uaps.load_project(tmp_path / "imp"), tmp_path / "oas")
    assert _load_all(out)["research-flow.json"] == "Flow"
