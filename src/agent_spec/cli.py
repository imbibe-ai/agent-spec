"""The ``agent-spec`` command line."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import List, Optional

import typer

from . import __version__, scaffold
from .diagnostics import CODES, Severity
from .loader import find_project_root, load_project
from .validator import validate as run_validate

app = typer.Typer(
    name="agent-spec",
    help="Agent Spec: define once, build consistently, execute anywhere. An open-source initiative by Imbibe AI.",
    no_args_is_help=True,
    add_completion=False,
    pretty_exceptions_enable=False,
)
schema_app = typer.Typer(help="Show or export the JSON Schemas.", no_args_is_help=True)
app.add_typer(schema_app, name="schema")


def _echo_changes(ch: scaffold.Changes, root: Path) -> None:
    for p in ch.created:
        typer.echo(f"  created  {_rel(p, root)}")
    for p in ch.updated:
        typer.echo(f"  updated  {_rel(p, root)}")


def _rel(p: Path, root: Path) -> str:
    try:
        return str(p.resolve().relative_to(root.resolve()))
    except ValueError:
        return str(p)


def _root(path: Optional[Path]) -> Path:
    start = path or Path.cwd()
    root = find_project_root(start)
    if root is None:
        typer.secho(f"No agent-project.yaml in {start.resolve()} or any parent folder. Run `agent-spec init` first.", fg="red", err=True)
        raise typer.Exit(2)
    return root


def _fail(e: Exception) -> None:
    typer.secho(str(e), fg="red", err=True)
    raise typer.Exit(1)


def _version(value: bool) -> None:
    if value:
        typer.echo(f"agent-spec {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(False, "--version", callback=_version, is_eager=True, help="Show the version and exit."),
) -> None:
    pass


# ---------------------------------------------------------------- init / add

@app.command()
def init(
    name: str = typer.Argument(..., help="Project name (lowercase, hyphens), also the folder to create."),
    directory: Optional[Path] = typer.Option(None, "--dir", help="Create the project here instead of ./<name>."),
    description: str = typer.Option("An LLM application built with Agent Spec.", help="One-line description."),
    provider: str = typer.Option("openai", help="Model provider for the default model alias."),
    model: str = typer.Option("set-me", help="Model id for the dev environment."),
    force: bool = typer.Option(False, help="Overwrite existing files."),
) -> None:
    """Create a new project: manifest, AGENTS.md, constitution, a first spec, one agent and one eval suite."""
    target = directory or Path(name)
    try:
        ch = scaffold.init_project(target, name, description=description, provider=provider, model=model, force=force)
    except scaffold.ScaffoldError as e:
        _fail(e)
    typer.echo(f"Created Agent Spec project {name!r} in {target}")
    _echo_changes(ch, target)
    typer.echo(f"\nNext: cd {target} && agent-spec validate")


@app.command("add-agent")
def add_agent(
    name: str,
    role: Optional[str] = typer.Option(None, help="One line on what the agent is responsible for."),
    model: str = typer.Option("model:default", help="Model alias (model:<alias>)."),
    path: Optional[Path] = typer.Option(None, "--project", help="Project folder (default: nearest agent-project.yaml)."),
    force: bool = False,
) -> None:
    """Add agents/<name>/agent.yaml and instructions.md."""
    root = _root(path)
    try:
        _echo_changes(scaffold.add_agent(root, name, role=role, model=model, force=force), root)
    except scaffold.ScaffoldError as e:
        _fail(e)


@app.command("add-skill")
def add_skill(
    name: str,
    description: Optional[str] = typer.Option(None, help="What the skill does and when to use it (Agent Skills 'description')."),
    agent: Optional[str] = typer.Option(None, help="Also bind the skill to this agent."),
    path: Optional[Path] = typer.Option(None, "--project"),
    force: bool = False,
) -> None:
    """Add skills/<name>/SKILL.md in the Agent Skills format."""
    root = _root(path)
    try:
        _echo_changes(scaffold.add_skill(root, name, description=description, agent=agent, force=force), root)
    except scaffold.ScaffoldError as e:
        _fail(e)


@app.command("add-tool")
def add_tool(
    name: str,
    description: Optional[str] = typer.Option(None, help="What the tool does; this is what the model sees."),
    side_effects: str = typer.Option("none", "--side-effects", help="none, read, write or external."),
    approval: Optional[str] = typer.Option(None, help="never, first-use or always (write/external default to always)."),
    agent: Optional[str] = typer.Option(None, help="Also bind the tool to this agent."),
    path: Optional[Path] = typer.Option(None, "--project"),
    force: bool = False,
) -> None:
    """Add a native tool contract (tools/<name>.yaml) and a Python stub in src/tools/."""
    root = _root(path)
    try:
        _echo_changes(scaffold.add_tool(root, name, description=description, side_effects=side_effects, approval=approval, agent=agent, force=force), root)
    except scaffold.ScaffoldError as e:
        _fail(e)


@app.command("add-workflow")
def add_workflow(
    name: str,
    agents: Optional[str] = typer.Option(None, help="Comma-separated agents to run in order, e.g. researcher,writer."),
    approval: bool = typer.Option(False, help="Add a human approval step before the last agent."),
    path: Optional[Path] = typer.Option(None, "--project"),
    force: bool = False,
) -> None:
    """Add workflows/<name>.yaml."""
    root = _root(path)
    names = [a.strip() for a in agents.split(",") if a.strip()] if agents else []
    try:
        _echo_changes(scaffold.add_workflow(root, name, agents=names, approval=approval, force=force), root)
    except scaffold.ScaffoldError as e:
        _fail(e)


@app.command("add-eval")
def add_eval(
    name: str,
    target: str = typer.Option(..., help="What to evaluate: agent:<name>, workflow:<name> or tool:<name>."),
    covers: Optional[str] = typer.Option(None, help="Comma-separated requirement ids, e.g. REQ-001,REQ-002."),
    path: Optional[Path] = typer.Option(None, "--project"),
    force: bool = False,
) -> None:
    """Add evals/<name>/eval.yaml and a starter dataset."""
    root = _root(path)
    reqs = [c.strip() for c in covers.split(",") if c.strip()] if covers else None
    try:
        _echo_changes(scaffold.add_eval(root, name, target_ref=target, covers=reqs, force=force), root)
    except scaffold.ScaffoldError as e:
        _fail(e)


@app.command("new-spec")
def new_spec(
    title: str = typer.Argument(..., help="Feature title, e.g. 'literature search'."),
    path: Optional[Path] = typer.Option(None, "--project"),
) -> None:
    """Start a feature: specs/NNN-<slug>/ with spec, clarify, plan, tasks and release templates."""
    root = _root(path)
    try:
        _echo_changes(scaffold.new_spec(root, title), root)
    except scaffold.ScaffoldError as e:
        _fail(e)


# ---------------------------------------------------------------- validate / status

@app.command()
def validate(
    path: Optional[Path] = typer.Argument(None, help="Project folder (default: nearest agent-project.yaml)."),
    output: str = typer.Option("text", "--format", help="text or json."),
    strict: bool = typer.Option(False, help="Treat warnings as errors."),
    quiet: bool = typer.Option(False, "-q", "--quiet", help="Print errors only."),
) -> None:
    """Validate the project: schemas, cross-references, workflows, evals and security rules."""
    root = _root(path) if path is None or not (path / "agent-project.yaml").is_file() else path.resolve()
    report = run_validate(root)
    failed = bool(report.errors) or (strict and bool(report.warnings))
    if output == "json":
        typer.echo(json.dumps(report.to_dict(), indent=2))
        raise typer.Exit(1 if failed else 0)
    for d in report.diagnostics:
        if quiet and d.severity is not Severity.ERROR:
            continue
        colour = {"error": "red", "warning": "yellow"}.get(d.severity.value)
        typer.secho(d.format(root), fg=colour)
    summary = f"{len(report.errors)} error(s), {len(report.warnings)} warning(s)"
    if failed:
        typer.secho(f"✗ {report.bundle.root.name}: {summary}", fg="red")
    else:
        typer.secho(f"✓ {report.bundle.root.name} is valid: {summary}", fg="green")
    raise typer.Exit(1 if failed else 0)


@app.command()
def status(path: Optional[Path] = typer.Argument(None)) -> None:
    """Show where each feature stands in the lifecycle (specify → … → release)."""
    from .lifecycle import status as lifecycle_status

    root = _root(path)
    st = lifecycle_status(load_project(root))
    typer.echo(f"constitution: {'yes' if st.constitution else 'missing'}")
    if not st.features:
        typer.echo("no features yet: agent-spec new-spec '<title>'")
        return
    for f in st.features:
        typer.echo(
            f"{f.name}: next stage {f.stage} | requirements {len(f.requirements)} | open questions {f.open_questions} | "
            f"tasks {f.tasks_done}/{f.tasks_total} | covered by evals {len(f.covered)}/{len(f.requirements)}"
        )
        if f.uncovered:
            typer.echo(f"  not covered: {', '.join(f.uncovered)}")


@app.command()
def explain(code: str = typer.Argument(..., help="A diagnostic code such as AS304.")) -> None:
    """Explain a diagnostic code."""
    code = code.upper()
    if code not in CODES:
        _fail(ValueError(f"unknown code {code}; codes are AS001 to AS600, listed in SPECIFICATION.md section 9"))
    typer.echo(f"{code}: {CODES[code]}\nSee SPECIFICATION.md section 9 (https://github.com/imbibe-ai/agent-spec/blob/master/SPECIFICATION.md#9-validation-rules).")


# ---------------------------------------------------------------- schema

@schema_app.command("export")
def schema_export(out: Path = typer.Argument(Path("schemas-json"), help="Folder to write *.schema.json into.")) -> None:
    """Write every schema as JSON (what gets published at agentspec.imbibe.ai/schemas/)."""
    from .schema import export_json

    for p in export_json(out):
        typer.echo(f"  wrote {p}")


@schema_app.command("show")
def schema_show(kind: str = typer.Argument(..., help="Project, Agent, Tool, Workflow, EvalSuite or Skill.")) -> None:
    """Print one schema as JSON."""
    from .schema import KIND_TO_SCHEMA, SKILL_FRONTMATTER_SCHEMA, load_schemas

    names = {k.lower(): v for k, v in KIND_TO_SCHEMA.items()} | {"skill": SKILL_FRONTMATTER_SCHEMA}
    key = kind.lower()
    if key not in names:
        _fail(ValueError(f"unknown kind {kind!r}; choose one of {', '.join(sorted(names))}"))
    typer.echo(json.dumps(load_schemas()[names[key]], indent=2))


def run() -> None:  # pragma: no cover
    app()


if __name__ == "__main__":  # pragma: no cover
    sys.exit(app())

_ = List
