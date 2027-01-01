"""Check example projects against the draft v1alpha1 schemas.

This is a test aid for the Phase 1 schemas, not the Agent Spec validator. It
runs pass 1 only (JSON Schema per file) plus the one Agent Skills rule JSON
Schema cannot express (name must match the folder). Cross-reference checks
arrive with the SDK in Phase 4.

Usage: python scripts/validate_examples.py [path ...]
"""
from __future__ import annotations

import sys
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_DIR = ROOT / "schemas" / "v1alpha1"
KIND_TO_SCHEMA = {
    "Project": "project.schema.yaml",
    "Agent": "agent.schema.yaml",
    "Tool": "tool.schema.yaml",
    "Workflow": "workflow.schema.yaml",
    "EvalSuite": "eval-suite.schema.yaml",
}


def load_registry() -> tuple[Registry, dict[str, dict]]:
    schemas = {p.name: yaml.safe_load(p.read_text()) for p in SCHEMA_DIR.glob("*.schema.yaml")}
    registry = Registry()
    for name, schema in schemas.items():
        resource = Resource.from_contents(schema)
        registry = registry.with_resource(schema["$id"], resource)
    return registry, schemas


def validator_for(file_name: str, registry: Registry, schemas: dict[str, dict]) -> Draft202012Validator:
    schema = schemas[file_name]
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, registry=registry)


def split_frontmatter(text: str) -> dict:
    if not text.startswith("---"):
        raise ValueError("SKILL.md must start with YAML frontmatter")
    _, front, _ = text.split("---", 2)
    return yaml.safe_load(front)


def validate_project(project_dir: Path, registry: Registry, schemas: dict[str, dict]) -> list[str]:
    errors: list[str] = []
    for path in sorted(project_dir.rglob("*.yaml")):
        doc = yaml.safe_load(path.read_text())
        kind = doc.get("kind") if isinstance(doc, dict) else None
        if kind not in KIND_TO_SCHEMA:
            errors.append(f"{path}: unknown or missing kind {kind!r}")
            continue
        v = validator_for(KIND_TO_SCHEMA[kind], registry, schemas)
        for err in v.iter_errors(doc):
            loc = "/".join(str(p) for p in err.absolute_path) or "(root)"
            errors.append(f"{path}: {loc}: {err.message}")
    skill_v = validator_for("skill-frontmatter.schema.yaml", registry, schemas)
    for skill_md in sorted(project_dir.rglob("SKILL.md")):
        front = split_frontmatter(skill_md.read_text())
        for err in skill_v.iter_errors(front):
            errors.append(f"{skill_md}: {err.message}")
        if front.get("name") != skill_md.parent.name:
            errors.append(f"{skill_md}: name {front.get('name')!r} must match folder {skill_md.parent.name!r}")
    return errors


def main(argv: list[str]) -> int:
    registry, schemas = load_registry()
    targets = [Path(a) for a in argv] or sorted(p for p in (ROOT / "examples").iterdir() if p.is_dir())
    failed = False
    for project in targets:
        errors = validate_project(project, registry, schemas)
        status = "ok" if not errors else f"{len(errors)} error(s)"
        print(f"{project.relative_to(ROOT) if project.is_absolute() else project}: {status}")
        for e in errors:
            print("  -", e)
        failed |= bool(errors)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
