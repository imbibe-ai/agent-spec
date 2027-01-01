"""Validate every example project with the SDK. Usage: python scripts/validate_examples.py [path ...]

Kept for CI and for people without the CLI installed; `agent-spec validate` does the same.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import agent_spec  # noqa: E402


def main(argv: list[str]) -> int:
    targets = [Path(a) for a in argv] or sorted(p for p in (ROOT / "examples").iterdir() if (p / "agent-project.yaml").is_file())
    failed = False
    for project in targets:
        report = agent_spec.validate(project)
        status = "ok" if report.ok else f"{len(report.errors)} error(s)"
        print(f"{project}: {status}, {len(report.warnings)} warning(s)")
        for d in report.diagnostics:
            print("  -", d.format(report.bundle.root))
        failed |= not report.ok
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
