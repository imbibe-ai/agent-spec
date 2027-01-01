import agent_spec
import pytest

from conftest import RESEARCH


def test_loads_every_component():
    b = agent_spec.load_project(RESEARCH)
    assert b.name == "research-assistant"
    assert set(b.agents) == {"researcher", "writer"}
    assert set(b.tools) == {"citation-formatter"}
    assert set(b.workflows) == {"research-pipeline"}
    assert set(b.evals) == {"research-quality"}
    assert set(b.skills) == {"literature-review"}
    assert not b.diagnostics.errors


def test_manifest_path_is_accepted():
    assert agent_spec.load_project(RESEARCH / "agent-project.yaml").name == "research-assistant"


def test_missing_manifest(tmp_path):
    b = agent_spec.load_project(tmp_path)
    assert b.diagnostics.codes() == ["AS010"]
    with pytest.raises(agent_spec.ProjectLoadError):
        agent_spec.load_project(tmp_path, strict=True)


def test_yaml_without_agentspec_apiversion_is_ignored(project):
    project.write("evals/research-quality/datasets/extra.yaml", {"cases": [{"input": 1}]})
    assert "AS002" not in project.codes()


def test_documents_outside_discovery_paths_warn(project):
    doc = project.read("tools/citation-formatter.yaml")
    project.write("misc/tool.yaml", doc)
    assert "AS104" in project.codes()


def test_custom_paths(project):
    (project.root / "tools").rename(project.root / "native-tools")
    project.edit("agent-project.yaml", lambda d: d["spec"].setdefault("paths", {}).update(tools="native-tools"))
    b = agent_spec.load_project(project.root)
    assert "citation-formatter" in b.tools


def test_prompts_are_discovered(project):
    project.write("prompts/summarize.prompt", "---\nversion: 1.2.0\nmodel: x\n---\nSummarize {{topic}}\n")
    b = agent_spec.load_project(project.root)
    assert b.prompts["summarize"].version == "1.2.0"
    assert b.prompts["summarize"].template.strip() == "Summarize {{topic}}"


def test_find_project_root():
    from agent_spec.loader import find_project_root

    assert find_project_root(RESEARCH / "agents" / "researcher") == RESEARCH
