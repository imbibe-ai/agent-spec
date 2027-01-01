from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Callable

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"
RESEARCH = EXAMPLES / "research-assistant"


@pytest.fixture
def project(tmp_path: Path) -> "ProjectCopy":
    """A writable copy of the research-assistant example."""
    dest = tmp_path / "research-assistant"
    shutil.copytree(RESEARCH, dest, ignore=shutil.ignore_patterns("build", "__pycache__"))
    return ProjectCopy(dest)


class ProjectCopy:
    def __init__(self, root: Path):
        self.root = root

    def read(self, rel: str) -> Any:
        return yaml.safe_load((self.root / rel).read_text())

    def write(self, rel: str, doc: Any) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(doc if isinstance(doc, str) else yaml.safe_dump(doc, sort_keys=False))

    def edit(self, rel: str, fn: Callable[[Any], Any]) -> None:
        doc = self.read(rel)
        out = fn(doc)
        self.write(rel, out if isinstance(out, str) else doc)

    def codes(self) -> list[str]:
        import agent_spec

        return agent_spec.validate(self.root).diagnostics.codes()
