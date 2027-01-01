"""The Agent Spec development lifecycle and its status.

Stages: Constitution → Specify → Clarify → Plan → Tasks → Implement →
Evaluate → Release. Stages 1–5 and 8 are Markdown files under
``spec.lifecycle.specs`` (Spec Kit compatible); stage 6 is the code and
documents; stage 7 is ``agent-spec evaluate``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .loader import ProjectBundle

STAGES = ("constitution", "specify", "clarify", "plan", "tasks", "implement", "evaluate", "release")
CLARIFY_MARK = re.compile(r"\[NEEDS CLARIFICATION[^\]]*\]")
TASK_RE = re.compile(r"^\s*[-*] \[( |x|X)\]", re.MULTILINE)


@dataclass
class FeatureStatus:
    folder: Path
    requirements: list[str] = field(default_factory=list)
    open_questions: int = 0
    has_plan: bool = False
    tasks_done: int = 0
    tasks_total: int = 0
    covered: list[str] = field(default_factory=list)
    has_release: bool = False

    @property
    def name(self) -> str:
        return self.folder.name

    @property
    def uncovered(self) -> list[str]:
        return [r for r in self.requirements if r not in self.covered]

    @property
    def stage(self) -> str:
        """The first stage that is not finished."""
        if not self.requirements:
            return "specify"
        if self.open_questions:
            return "clarify"
        if not self.has_plan:
            return "plan"
        if self.tasks_total == 0:
            return "tasks"
        if self.tasks_done < self.tasks_total:
            return "implement"
        if self.uncovered:
            return "evaluate"
        if not self.has_release:
            return "release"
        return "done"


@dataclass
class LifecycleStatus:
    constitution: Path | None
    features: list[FeatureStatus]


INLINE_CODE = re.compile(r"`[^`\n]*`")


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""


def _prose(text: str) -> str:
    """Text without inline code, so templates can show the marker without counting it."""
    return INLINE_CODE.sub("", text)


def _is_template(text: str) -> bool:
    return "<!--" in text and text.count("<") > 4 and not re.search(r"^\|\s*[A-Za-z].*\|\s*(Agent|Tool|Workflow|EvalSuite)\s*\|\s*`[a-z]", text, re.M)


def status(bundle: ProjectBundle) -> LifecycleStatus:
    spec = bundle.project.spec
    specs_dir = bundle.root / spec.lifecycle.specs
    constitution = bundle.root / spec.lifecycle.constitution
    req_re = re.compile(spec.lifecycle.requirement_id_pattern)
    covered = {r for e in bundle.evals.values() for r in e.doc.spec.covers}
    features = []
    if specs_dir.is_dir():
        for folder in sorted(p for p in specs_dir.iterdir() if p.is_dir() and (p / "spec.md").is_file()):
            spec_md = _read(folder / "spec.md")
            reqs = sorted(set(req_re.findall(spec_md)))
            tasks = TASK_RE.findall(_read(folder / "tasks.md"))
            plan = _read(folder / "plan.md")
            release = _read(folder / "release.md")
            features.append(FeatureStatus(
                folder=folder,
                requirements=reqs,
                open_questions=len(CLARIFY_MARK.findall(_prose(spec_md))) + len(CLARIFY_MARK.findall(_prose(_read(folder / "clarify.md")))),
                has_plan=bool(plan) and not _is_template(plan),
                tasks_done=sum(1 for t in tasks if t.lower() == "x"),
                tasks_total=len(tasks),
                covered=[r for r in reqs if r in covered],
                has_release=bool(release) and "## Version" in release and not re.search(r"Project version[^\n]*:\s*$", release, re.M),
            ))
    return LifecycleStatus(constitution if constitution.is_file() else None, features)
