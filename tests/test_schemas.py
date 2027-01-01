"""JSON Schema tests (validation pass 1)."""
import copy

import pytest
import yaml

from uaps.schema import KIND_TO_SCHEMA, load_schemas, validator

from conftest import RESEARCH


def test_all_schemas_are_valid_json_schema():
    for name in load_schemas():
        validator(name)  # raises if the schema itself is invalid


def test_every_kind_has_a_schema():
    assert set(KIND_TO_SCHEMA) == {"Project", "Agent", "Tool", "Workflow", "EvalSuite", "Policy", "Pipeline", "Deployment"}


def _tool():
    return yaml.safe_load((RESEARCH / "tools" / "citation-formatter.yaml").read_text())


def test_external_tool_requires_approval():
    doc = _tool()
    doc["spec"]["sideEffects"] = "external"
    v = validator("tool.schema.yaml")
    assert any("approval" in e.message for e in v.iter_errors(doc))
    doc["spec"]["approval"] = "always"
    assert list(v.iter_errors(doc)) == []


def test_tool_without_side_effect_class_is_rejected():
    doc = _tool()
    del doc["spec"]["sideEffects"]
    assert list(validator("tool.schema.yaml").iter_errors(doc))


def test_inline_secret_is_rejected():
    doc = yaml.safe_load((RESEARCH / "agent-project.yaml").read_text())
    doc["spec"]["models"]["default"]["apiKey"] = "sk-live-123"
    assert list(validator("project.schema.yaml").iter_errors(doc))


def test_remote_skill_must_be_pinned():
    doc = yaml.safe_load((RESEARCH / "agent-project.yaml").read_text())
    doc["spec"]["skills"] = [{"name": "pdf", "source": {"git": "https://example.com/skills.git"}}]
    assert list(validator("project.schema.yaml").iter_errors(doc))


def test_mcp_write_tool_policy_requires_approval():
    doc = yaml.safe_load((RESEARCH / "agent-project.yaml").read_text())
    doc["spec"]["mcpServers"][0]["toolPolicies"]["read_paper"] = {"sideEffects": "write"}
    assert list(validator("project.schema.yaml").iter_errors(doc))


@pytest.mark.parametrize("bad", ["PDF-Processing", "-pdf", "pdf--processing", "a" * 65])
def test_skill_name_rules_match_agent_skills(bad):
    v = validator("skill-frontmatter.schema.yaml")
    assert list(v.iter_errors({"name": bad, "description": "x"}))


def test_human_step_needs_human_block():
    doc = yaml.safe_load((RESEARCH / "workflows" / "research-pipeline.yaml").read_text())
    bad = copy.deepcopy(doc)
    del bad["spec"]["steps"][1]["human"]
    assert list(validator("workflow.schema.yaml").iter_errors(bad))


def test_export_json(tmp_path):
    from uaps.schema import export_json

    written = export_json(tmp_path)
    assert {p.name for p in written} >= {"agent.schema.json", "common.schema.json"}
    assert ".schema.yaml" not in (tmp_path / "agent.schema.json").read_text()
