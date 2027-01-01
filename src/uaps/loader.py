"""Load an UAPS project from disk.

Discovery rules (SPECIFICATION.md, "Project layout"):

* ``agent-project.yaml`` at the project root is the one required file.
* Every ``*.yaml``/``*.yml`` under the component paths (``paths:`` in the
  manifest; defaults ``agents``, ``tools``, ``workflows``, ``evals``) whose
  ``apiVersion`` is in the ``uaps.imbibe.ai`` group is indexed by ``kind``
  and ``metadata.name``. YAML files without that apiVersion (datasets, other
  tools' config) are ignored.
* Skills are folders with a ``SKILL.md`` under ``paths.skills``, plus the
  manifest's ``skills:`` entries.
* Prompts are files under ``paths.prompts`` with a known prompt suffix.

Loading runs validation pass 1 (JSON Schema per document). Documents that fail
it are reported and left out of the typed bundle, so later passes only see
well-formed documents.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Generic, Iterator, TypeVar

import yaml
from pydantic import ValidationError

from ._version import API_GROUP, API_VERSION
from .diagnostics import DiagnosticList
from .models import KIND_MODELS, Agent, Deployment, EvalSuite, Pipeline, Policy, Project, Prompt, Skill, SkillFrontmatter, Tool, Workflow
from .models.base import Document
from .models.prompt import PROMPT_SUFFIXES
from .refs import Ref, try_parse
from .schema import SKILL_FRONTMATTER_SCHEMA, validator, validator_for_kind

MANIFEST = "agent-project.yaml"
_SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", ".tox"}

D = TypeVar("D", bound=Document)


class ProjectLoadError(Exception):
    def __init__(self, diagnostics: DiagnosticList):
        self.diagnostics = diagnostics
        super().__init__("\n".join(d.format() for d in diagnostics.errors))


@dataclass
class Loaded(Generic[D]):
    """A typed document plus where it came from."""

    doc: D
    path: Path
    raw: dict[str, Any]

    @property
    def name(self) -> str:
        return self.doc.metadata.name

    @property
    def folder(self) -> Path:
        return self.path.parent


@dataclass
class ProjectBundle:
    """Everything the loader found, indexed by name."""

    root: Path
    manifest: Loaded[Project] | None
    agents: dict[str, Loaded[Agent]] = field(default_factory=dict)
    tools: dict[str, Loaded[Tool]] = field(default_factory=dict)
    workflows: dict[str, Loaded[Workflow]] = field(default_factory=dict)
    evals: dict[str, Loaded[EvalSuite]] = field(default_factory=dict)
    policies: dict[str, Loaded[Policy]] = field(default_factory=dict)
    pipelines: dict[str, Loaded[Pipeline]] = field(default_factory=dict)
    deployments: dict[str, Loaded[Deployment]] = field(default_factory=dict)
    skills: dict[str, Skill] = field(default_factory=dict)
    prompts: dict[str, Prompt] = field(default_factory=dict)
    diagnostics: DiagnosticList = field(default_factory=DiagnosticList)

    # -- convenience ---------------------------------------------------------
    @property
    def project(self) -> Project:
        if self.manifest is None:
            raise ProjectLoadError(self.diagnostics)
        return self.manifest.doc

    @property
    def name(self) -> str:
        return self.project.metadata.name

    def documents(self) -> Iterator[Loaded[Any]]:
        if self.manifest:
            yield self.manifest
        for group in (self.agents, self.tools, self.workflows, self.evals, self.policies, self.pipelines, self.deployments):
            yield from group.values()

    def resolve(self, ref: str | Ref) -> Any | None:
        """The component a reference points at, or ``None``.

        ``mcp:`` references resolve to the manifest's server entry; ``model:``
        to the model profile.
        """
        r = ref if isinstance(ref, Ref) else try_parse(ref)
        if r is None:
            return None
        if r.kind == "agent":
            return self.agents.get(r.name)
        if r.kind == "tool":
            return self.tools.get(r.name)
        if r.kind == "workflow":
            return self.workflows.get(r.name)
        if r.kind == "skill":
            return self.skills.get(r.name)
        if r.kind == "prompt":
            return self.prompts.get(r.name)
        if r.kind == "model":
            return self.project.spec.models.get(r.name) if self.manifest else None
        if r.kind == "mcp":
            return self.project.spec.mcp_server(r.server or "") if self.manifest else None
        if r.kind == "policy":
            return self.policies.get(r.name)
        if r.kind == "pipeline":
            return self.pipelines.get(r.name)
        return None

    def instructions_text(self, agent: Loaded[Agent]) -> str | None:
        """The agent's system instructions as text, from whichever source it uses."""
        ins = agent.doc.spec.instructions
        if hasattr(ins, "text"):
            return ins.text  # type: ignore[union-attr]
        if hasattr(ins, "file"):
            p = agent.folder / ins.file  # type: ignore[union-attr]
            return p.read_text(encoding="utf-8") if p.is_file() else None
        r = try_parse(ins.prompt)  # type: ignore[union-attr]
        prompt = self.prompts.get(r.name) if r else None
        return prompt.template if prompt else None


# ---------------------------------------------------------------- helpers

def read_yaml(path: Path, diags: DiagnosticList) -> Any:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as e:
        diags.error("AS001", f"cannot read file: {e}", path)
    except yaml.YAMLError as e:
        diags.error("AS001", f"invalid YAML: {e}", path)
    return None


def split_frontmatter(text: str) -> tuple[dict[str, Any] | None, str]:
    """``(frontmatter, body)``; frontmatter is ``None`` when the text has none."""
    if not text.startswith("---"):
        return None, text
    m = re.match(r"^---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)(.*)$", text, re.DOTALL)
    if not m:
        return None, text
    data = yaml.safe_load(m.group(1))
    return (data if isinstance(data, dict) else None), m.group(2)


def _pointer(path: Any) -> str:
    return "/".join(str(p) for p in path)


def _schema_check(doc: dict[str, Any], kind: str, path: Path, diags: DiagnosticList) -> bool:
    ok = True
    for err in sorted(validator_for_kind(kind).iter_errors(doc), key=lambda e: list(e.absolute_path)):
        diags.error("AS100", err.message, path, _pointer(err.absolute_path))
        ok = False
    return ok


def _iter_yaml(folder: Path) -> Iterator[Path]:
    if not folder.is_dir():
        return
    for p in sorted(folder.rglob("*")):
        if any(part in _SKIP_DIRS for part in p.parts):
            continue
        if p.is_file() and p.suffix in (".yaml", ".yml"):
            yield p


def _typed(kind: str, raw: dict[str, Any], path: Path, diags: DiagnosticList) -> Document | None:
    try:
        return KIND_MODELS[kind].model_validate(raw)
    except ValidationError as e:  # schema and model disagree: a bug in the models, reported as such
        for err in e.errors():
            diags.error("AS100", f"model: {err['msg']}", path, _pointer(err["loc"]))
        return None


# ---------------------------------------------------------------- load

def find_project_root(start: Path) -> Path | None:
    """Nearest folder at or above ``start`` that holds agent-project.yaml."""
    start = start.resolve()
    for p in [start, *start.parents]:
        if (p / MANIFEST).is_file():
            return p
    return None


def load_project(path: str | Path = ".", *, strict: bool = False) -> ProjectBundle:
    """Load the project at ``path`` (a folder, or the manifest file itself).

    With ``strict=True`` raise :class:`ProjectLoadError` if any error was found
    while loading. Cross-reference checks are not run here; see
    :func:`uaps.validate`.
    """
    p = Path(path)
    root = p.parent if p.is_file() else p
    root = root.resolve()
    diags = DiagnosticList()
    bundle = ProjectBundle(root=root, manifest=None, diagnostics=diags)

    manifest_path = root / MANIFEST
    if not manifest_path.is_file():
        diags.error("AS010", f"no {MANIFEST} in {root}", root)
        if strict:
            raise ProjectLoadError(diags)
        return bundle

    raw = read_yaml(manifest_path, diags)
    if isinstance(raw, dict) and raw.get("kind") == "Project" and _schema_check(raw, "Project", manifest_path, diags):
        model = _typed("Project", raw, manifest_path, diags)
        if model is not None:
            bundle.manifest = Loaded(model, manifest_path, raw)  # type: ignore[arg-type]
    elif isinstance(raw, dict) and raw.get("kind") != "Project":
        diags.error("AS002", f"{MANIFEST} must have kind: Project, found {raw.get('kind')!r}", manifest_path)
    elif raw is not None and not isinstance(raw, dict):
        diags.error("AS002", f"{MANIFEST} must be a mapping", manifest_path)

    paths = bundle.manifest.doc.spec.paths if bundle.manifest else None
    comp_dirs = {
        "agents": root / (paths.agents if paths else "agents"),
        "tools": root / (paths.tools if paths else "tools"),
        "workflows": root / (paths.workflows if paths else "workflows"),
        "evals": root / (paths.evals if paths else "evals"),
        "policies": root / (paths.policies if paths else "policies"),
        "pipelines": root / (paths.pipelines if paths else "pipelines"),
        "deployment": root / (paths.deployment if paths else "deployment"),
    }
    build_dir = (root / (paths.build if paths else "build")).resolve()

    seen: set[Path] = set()
    groups = {"Agent": bundle.agents, "Tool": bundle.tools, "Workflow": bundle.workflows, "EvalSuite": bundle.evals,
              "Policy": bundle.policies, "Pipeline": bundle.pipelines, "Deployment": bundle.deployments}
    for folder in comp_dirs.values():
        for yp in _iter_yaml(folder):
            if yp.resolve() in seen:
                continue
            seen.add(yp.resolve())
            _load_component(yp, groups, diags)

    # UAPS documents elsewhere in the tree are almost always a mistake.
    for yp in _iter_yaml(root):
        rp = yp.resolve()
        if rp in seen or rp == manifest_path.resolve() or build_dir in rp.parents:
            continue
        head = read_yaml(yp, DiagnosticList())
        if isinstance(head, dict) and str(head.get("apiVersion", "")).startswith(API_GROUP + "/"):
            if head.get("kind") == "Project":
                diags.error("AS012", "only the root agent-project.yaml may be a Project", yp)
            else:
                diags.warning("AS104", f"{head.get('kind')} document is outside the discovery paths and was ignored", yp)

    _load_skills(bundle, root / (paths.skills if paths else "skills"), diags)
    _load_prompts(bundle, root / (paths.prompts if paths else "prompts"), diags)

    if strict and diags.errors:
        raise ProjectLoadError(diags)
    return bundle


def _load_component(yp: Path, groups: dict[str, dict[str, Loaded[Any]]], diags: DiagnosticList) -> None:
    raw = read_yaml(yp, diags)
    if not isinstance(raw, dict):
        return
    api = raw.get("apiVersion")
    if not (isinstance(api, str) and api.startswith(API_GROUP + "/")):
        return  # not an UAPS document (e.g. a YAML dataset)
    if api != API_VERSION:
        diags.error("AS003", f"unsupported apiVersion {api!r}; this SDK reads {API_VERSION}", yp)
        return
    kind = raw.get("kind")
    if kind == "Project":
        diags.error("AS012", "only the root agent-project.yaml may be a Project", yp)
        return
    if kind not in groups:
        diags.error("AS002", f"unknown kind {kind!r}; expected one of {', '.join(groups)}", yp)
        return
    if not _schema_check(raw, kind, yp, diags):
        return
    model = _typed(kind, raw, yp, diags)
    if model is None:
        return
    name = model.metadata.name
    group = groups[kind]
    if name in group:
        diags.error("AS011", f"{kind} {name!r} is also defined in {group[name].path}", yp)
        return
    group[name] = Loaded(model, yp, raw)


def _load_skill_folder(folder: Path, origin: str, diags: DiagnosticList) -> Skill | None:
    skill_md = folder / "SKILL.md"
    if not skill_md.is_file():
        diags.error("AS205", f"skill folder has no SKILL.md: {folder}", folder)
        return None
    try:
        front, body = split_frontmatter(skill_md.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        diags.error("AS102", f"invalid YAML frontmatter: {e}", skill_md)
        return None
    if front is None:
        diags.error("AS102", "SKILL.md must start with YAML frontmatter between --- lines", skill_md)
        return None
    ok = True
    for err in validator(SKILL_FRONTMATTER_SCHEMA).iter_errors(front):
        diags.error("AS100", err.message, skill_md, _pointer(err.absolute_path))
        ok = False
    if front.get("name") != folder.name:
        diags.error("AS103", f"name {front.get('name')!r} must match the folder name {folder.name!r}", skill_md)
        ok = False
    if not ok:
        return None
    fm = SkillFrontmatter.model_validate(front)
    return Skill(name=fm.name, origin=origin, folder=folder, frontmatter=fm, body=body)


def _load_skills(bundle: ProjectBundle, skills_dir: Path, diags: DiagnosticList) -> None:
    if skills_dir.is_dir():
        for sub in sorted(p for p in skills_dir.iterdir() if p.is_dir() and not p.name.startswith(".")):
            if not (sub / "SKILL.md").is_file():
                continue
            skill = _load_skill_folder(sub, "local", diags)
            if skill:
                bundle.skills[skill.name] = skill
    if not bundle.manifest:
        return
    mpath = bundle.manifest.path
    for i, entry in enumerate(bundle.manifest.doc.spec.skills):
        loc = f"spec/skills/{i}"
        if entry.name in bundle.skills:
            diags.error("AS011", f"skill {entry.name!r} is both a local skill and a manifest entry", mpath, loc)
            continue
        src = entry.source
        if hasattr(src, "path"):
            folder = (bundle.root / src.path).resolve()  # type: ignore[union-attr]
            if not folder.is_dir():
                diags.error("AS205", f"skill path {src.path!r} does not exist", mpath, loc)  # type: ignore[union-attr]
                continue
            skill = _load_skill_folder(folder, "path", diags)
            if skill:
                if skill.name != entry.name:
                    diags.error("AS103", f"manifest names this skill {entry.name!r} but SKILL.md says {skill.name!r}", mpath, loc)
                    continue
                bundle.skills[skill.name] = skill
        else:
            bundle.skills[entry.name] = Skill(name=entry.name, origin="git", git=src.git, commit=src.commit)  # type: ignore[union-attr]


def _load_prompts(bundle: ProjectBundle, prompts_dir: Path, diags: DiagnosticList) -> None:
    if not prompts_dir.is_dir():
        return
    for p in sorted(prompts_dir.rglob("*")):
        if not p.is_file() or p.suffix not in PROMPT_SUFFIXES:
            continue
        try:
            front, body = split_frontmatter(p.read_text(encoding="utf-8"))
        except (yaml.YAMLError, UnicodeDecodeError) as e:
            diags.error("AS001", f"cannot read prompt: {e}", p)
            continue
        front = front or {}
        name = str(front.get("name") or p.stem.split(".")[0])
        version = front.get("version")
        if name in bundle.prompts:
            diags.error("AS011", f"prompt {name!r} is also defined in {bundle.prompts[name].path}", p)
            continue
        bundle.prompts[name] = Prompt(
            name=name, path=p, version=str(version) if version is not None else None,
            format=p.suffix.lstrip("."), frontmatter=front, template=body,
        )
