"""Access to the bundled JSON Schemas (v1alpha1).

The YAML files under ``schemas/v1alpha1`` in the repository are the normative
schemas. Wheels ship a copy as ``uaps/_schemas``; an editable or source
checkout reads the repository folder directly.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

SCHEMA_VERSION = "v1alpha1"

#: Which schema file validates which ``kind``.
KIND_TO_SCHEMA: dict[str, str] = {
    "Project": "project.schema.yaml",
    "Agent": "agent.schema.yaml",
    "Tool": "tool.schema.yaml",
    "Workflow": "workflow.schema.yaml",
    "EvalSuite": "eval-suite.schema.yaml",
    "Policy": "policy.schema.yaml",
    "Pipeline": "pipeline.schema.yaml",
    "Deployment": "deployment.schema.yaml",
}
SKILL_FRONTMATTER_SCHEMA = "skill-frontmatter.schema.yaml"


def schema_dir(version: str = SCHEMA_VERSION) -> Path:
    """Folder that holds the schema files for ``version``."""
    here = Path(__file__).resolve().parent
    candidates = [
        here / "_schemas" / version,  # installed wheel
        here.parent.parent / "schemas" / version,  # source checkout (src/uaps -> repo root)
    ]
    for c in candidates:
        if c.is_dir():
            return c
    raise FileNotFoundError(f"UAPS schemas {version} not found (looked in {', '.join(map(str, candidates))})")


@lru_cache(maxsize=4)
def load_schemas(version: str = SCHEMA_VERSION) -> dict[str, dict[str, Any]]:
    """All schema documents for ``version``, keyed by file name."""
    return {p.name: yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted(schema_dir(version).glob("*.schema.yaml"))}


@lru_cache(maxsize=4)
def registry(version: str = SCHEMA_VERSION) -> Registry:
    reg: Registry = Registry()
    for schema in load_schemas(version).values():
        reg = reg.with_resource(schema["$id"], Resource.from_contents(schema))
    return reg


@lru_cache(maxsize=32)
def validator(file_name: str, version: str = SCHEMA_VERSION) -> Draft202012Validator:
    """A compiled validator for one schema file, with cross-file ``$ref`` resolution."""
    schema = load_schemas(version)[file_name]
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, registry=registry(version))


def validator_for_kind(kind: str, version: str = SCHEMA_VERSION) -> Draft202012Validator:
    return validator(KIND_TO_SCHEMA[kind], version)


def export_json(out_dir: Path, version: str = SCHEMA_VERSION) -> list[Path]:
    """Write every schema as ``*.schema.json`` with ``$ref`` targets rewritten to ``.json``.

    This is what gets published at https://uaps.imbibe.ai/schemas/<version>/.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, schema in load_schemas(version).items():
        text = json.dumps(schema, indent=2, sort_keys=False)
        text = text.replace(".schema.yaml", ".schema.json")
        target = out_dir / name.replace(".yaml", ".json")
        target.write_text(text + "\n", encoding="utf-8")
        written.append(target)
    return written
