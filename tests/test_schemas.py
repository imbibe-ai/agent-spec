"""Schema tests for the Phase 1 drafts. Run with: pytest tests/"""
import copy
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from validate_examples import load_registry, validate_project, validator_for  # noqa: E402

EXAMPLE = ROOT / "examples" / "research-assistant"


@pytest.fixture(scope="module")
def reg():
    return load_registry()


def test_all_schemas_are_valid_json_schema(reg):
    registry, schemas = reg
    for name in schemas:
        validator_for(name, registry, schemas)  # raises if the schema itself is invalid


def test_example_project_validates(reg):
    assert validate_project(EXAMPLE, *reg) == []


def _tool():
    return yaml.safe_load((EXAMPLE / "tools" / "citation-formatter.yaml").read_text())


def test_external_tool_requires_approval(reg):
    doc = _tool()
    doc["spec"]["sideEffects"] = "external"
    v = validator_for("tool.schema.yaml", *reg)
    assert any("approval" in e.message for e in v.iter_errors(doc))
    doc["spec"]["approval"] = "always"
    assert list(v.iter_errors(doc)) == []


def test_tool_without_side_effect_class_is_rejected(reg):
    doc = _tool()
    del doc["spec"]["sideEffects"]
    assert list(validator_for("tool.schema.yaml", *reg).iter_errors(doc))


def test_inline_secret_is_rejected(reg):
    doc = yaml.safe_load((EXAMPLE / "agent-project.yaml").read_text())
    doc["spec"]["models"]["default"]["apiKey"] = "sk-live-123"
    assert list(validator_for("project.schema.yaml", *reg).iter_errors(doc))


def test_remote_skill_must_be_pinned(reg):
    doc = yaml.safe_load((EXAMPLE / "agent-project.yaml").read_text())
    doc["spec"]["skills"] = [{"name": "pdf", "source": {"git": "https://example.com/skills.git"}}]
    assert list(validator_for("project.schema.yaml", *reg).iter_errors(doc))


@pytest.mark.parametrize("bad", ["PDF-Processing", "-pdf", "pdf--processing", "a" * 65])
def test_skill_name_rules_match_agent_skills(reg, bad):
    v = validator_for("skill-frontmatter.schema.yaml", *reg)
    assert list(v.iter_errors({"name": bad, "description": "x"}))


def test_human_step_needs_human_block(reg):
    doc = yaml.safe_load((EXAMPLE / "workflows" / "research-pipeline.yaml").read_text())
    bad = copy.deepcopy(doc)
    del bad["spec"]["steps"][1]["human"]
    assert list(validator_for("workflow.schema.yaml", *reg).iter_errors(bad))
