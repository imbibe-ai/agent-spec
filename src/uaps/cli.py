"""The ``uaps`` command line."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, List, Optional

import typer

from . import __version__, scaffold
from .diagnostics import CODES, Severity
from .loader import find_project_root, load_project
from .validator import validate as run_validate

app = typer.Typer(
    name="uaps",
    help="Universal Agent Project Spec (UAPS): define once, build consistently, execute anywhere. An open-source initiative by Imbibe AI.",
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
        typer.secho(f"No agent-project.yaml in {start.resolve()} or any parent folder. Run `uaps init` first.", fg="red", err=True)
        raise typer.Exit(2)
    return root


def _load(path: Optional[Path]) -> Any:
    return load_project(_root(path))


def _fail(e: Exception) -> None:
    typer.secho(str(e), fg="red", err=True)
    raise typer.Exit(1)


def _version(value: bool) -> None:
    if value:
        typer.echo(f"uaps {__version__}")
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
    description: str = typer.Option("An LLM application built with UAPS.", help="One-line description."),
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
    typer.echo(f"Created UAPS project {name!r} in {target}")
    _echo_changes(ch, target)
    typer.echo(f"\nNext: cd {target} && uaps validate")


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


@app.command("add-policy")
def add_policy(
    name: str,
    description: Optional[str] = typer.Option(None, help="What the policy is for."),
    agent: Optional[str] = typer.Option(None, help="Apply it to this agent."),
    project: bool = typer.Option(False, "--all", help="Apply it to every agent (the manifest's spec.policies)."),
    path: Optional[Path] = typer.Option(None, "--project"),
    force: bool = False,
) -> None:
    """Add policies/<name>.yaml: permissions, denied tools and guardrails that tighten agents."""
    root = _root(path)
    try:
        _echo_changes(scaffold.add_policy(root, name, description=description, agent=agent, project=project, force=force), root)
    except scaffold.ScaffoldError as e:
        _fail(e)


speckit_app = typer.Typer(help="GitHub Spec Kit integration.", no_args_is_help=True)
app.add_typer(speckit_app, name="speckit")


@speckit_app.command("export")
def speckit_export(
    dest: Path = typer.Argument(Path("uaps-speckit-extension"), help="Folder to write the extension to."),
    force: bool = typer.Option(False, help="Overwrite a non-empty folder."),
) -> None:
    """Write the UAPS extension for Spec Kit (Evaluate and Release commands). Install it with: specify extension add --dev DEST"""
    from . import speckit

    try:
        files = speckit.export(dest, force=force)
    except FileExistsError as e:
        _fail(e)
    for f in files:
        typer.echo(f"  created  {f}")
    typer.echo(f"Install it in a Spec Kit project with: specify extension add --dev {dest}")


@app.command("serve")
def serve(
    target: str = typer.Option("langgraph", "--target", "-t", help="Build target that runs the agents."),
    host: str = typer.Option("127.0.0.1", help="Address to listen on (0.0.0.0 inside a container)."),
    port: int = typer.Option(8080),
    env: Optional[str] = typer.Option(None, help="Environment from the manifest."),
    public_url: Optional[str] = typer.Option(None, help="URL clients reach this server at, used in Agent Cards (default: UAPS_PUBLIC_URL or host:port)."),
    yes: bool = typer.Option(False, "--yes", help="Approve every request (trusted deployments only); otherwise approvals are denied."),
    path: Optional[Path] = typer.Option(None, "--project"),
) -> None:
    """Serve the project over HTTP: POST /run, and A2A for agents with spec.a2a.expose."""
    from . import serve as serving
    from .runtime.context import approve_all, deny_all

    bundle = _load(path)
    srv = serving.make_server(bundle, target, host, port, public_url=public_url,
                              run_kwargs={"environment": env, "approvals": approve_all if yes else deny_all})
    typer.echo(f"Serving {bundle.name} on {target} at {srv.public_url}  (A2A: {', '.join(sorted(srv.exposed)) or 'none'})")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


@app.command("export")
def export_cmd(
    fmt: str = typer.Argument(..., help="Format. Only oracle-agentspec for now."),
    out: Optional[Path] = typer.Option(None, "--out", help="Folder (default build/oracle-agentspec)."),
    env: Optional[str] = typer.Option(None, help="Environment whose variables fill model ids."),
    path: Optional[Path] = typer.Option(None, "--project"),
) -> None:
    """Export the project to another agent format: Oracle's Open Agent Specification JSON."""
    if fmt != "oracle-agentspec":
        _fail(ValueError(f"unknown format {fmt!r}; supported: oracle-agentspec"))
    from .oracle import write_export

    folder, ex = write_export(_load(path), out, env)
    typer.echo(f"wrote {len(ex.files)} Agent Spec file(s) to {folder}")
    if ex.lossy:
        typer.echo(f"{len(ex.lossy)} feature(s) have no Agent Spec field; see {folder / 'EXPORT_REPORT.md'}")


@app.command("import")
def import_cmd(
    fmt: str = typer.Argument(..., help="Format. Only oracle-agentspec for now."),
    source: Path = typer.Argument(..., help="An Agent Spec JSON or YAML file, or a folder of them."),
    into: Path = typer.Option(Path("."), "--into", help="Project folder to write (created if missing)."),
    name: Optional[str] = typer.Option(None, help="Project name for a new manifest."),
) -> None:
    """Import Oracle Agent Spec components (Agent, Swarm, Flow) as UAPS documents."""
    if fmt != "oracle-agentspec":
        _fail(ValueError(f"unknown format {fmt!r}; supported: oracle-agentspec"))
    from .oracle import import_components, read_components

    comps = read_components(source)
    if not comps:
        _fail(ValueError(f"no Agent Spec components found in {source}"))
    try:
        files, notes = import_components(comps, into, name=name)
    except ValueError as e:
        _fail(e)
    for f in files:
        typer.echo(f"wrote {f}")
    for n in notes:
        typer.secho(f"note: {n}", fg="yellow")
    typer.echo("Next: uaps validate" + (f" --project {into}" if into != Path(".") else ""))


deploy_app = typer.Typer(help="Deployment files (Docker Compose, Kubernetes).", no_args_is_help=True)
app.add_typer(deploy_app, name="deploy")


@deploy_app.command("render")
def deploy_render(
    name: str,
    out: Optional[Path] = typer.Option(None, "--out", help="Folder for the files (default build/deploy/<name>)."),
    path: Optional[Path] = typer.Option(None, "--project"),
) -> None:
    """Build the deployment's target and write docker-compose.yaml and kubernetes.yaml for it."""
    from .adapters.base import BuildError
    from .deploy import render

    bundle = _load(path)
    try:
        res = render(bundle, name, out)
    except (KeyError, BuildError) as e:
        _fail(e)
    for f in res.files:
        typer.echo(f"wrote {f}")
    typer.echo(f"build: {res.build_dir}")
    if res.secrets:
        typer.echo("secrets to supply: " + ", ".join(res.secrets))


a2a_app = typer.Typer(help="A2A Agent Cards.", no_args_is_help=True)
app.add_typer(a2a_app, name="a2a")


@a2a_app.command("card")
def a2a_card(
    agent: str,
    url: str = typer.Option("http://localhost:8080", help="Base URL the agent is served at."),
    path: Optional[Path] = typer.Option(None, "--project"),
) -> None:
    """Print the A2A Agent Card for an agent."""
    from .a2a import agent_card

    bundle = _load(path)
    if agent not in bundle.agents:
        _fail(ValueError(f"agent {agent!r} not found"))
    typer.echo(json.dumps(agent_card(bundle, bundle.agents[agent], url), indent=2))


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

def _adapter(name: str):
    from .adapters import UnknownTarget, get_adapter

    try:
        return get_adapter(name)
    except UnknownTarget as e:
        _fail(e)


@app.command()
def validate(
    path: Optional[Path] = typer.Argument(None, help="Project folder (default: nearest agent-project.yaml)."),
    output: str = typer.Option("text", "--format", help="text or json."),
    strict: bool = typer.Option(False, help="Treat warnings as errors."),
    quiet: bool = typer.Option(False, "-q", "--quiet", help="Print errors only."),
    target: Optional[str] = typer.Option(None, help="Also check portability to this build target."),
    verbose: bool = typer.Option(False, "-v", "--verbose", help="Also print info diagnostics (emulated features)."),
) -> None:
    """Validate the project: schemas, cross-references, workflows, evals and security rules."""
    root = _root(path) if path is None or not (path / "agent-project.yaml").is_file() else path.resolve()
    report = run_validate(root)
    if target and report.bundle.manifest is not None:
        report.diagnostics.extend(_adapter(target).check(report.bundle))
    failed = bool(report.errors) or (strict and bool(report.warnings))
    if output == "json":
        typer.echo(json.dumps(report.to_dict(), indent=2))
        raise typer.Exit(1 if failed else 0)
    for d in report.diagnostics:
        if quiet and d.severity is not Severity.ERROR:
            continue
        if d.severity is Severity.INFO and not verbose:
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
        typer.echo("no features yet: uaps new-spec '<title>'")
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
    typer.echo(f"{code}: {CODES[code]}\nSee SPECIFICATION.md section 9 (https://github.com/imbibe-ai/uaps/blob/master/SPECIFICATION.md#9-validation-rules).")


# ---------------------------------------------------------------- targets

@app.command()
def targets() -> None:
    """List build targets and whether their framework is installed."""
    from .adapters import all_adapters

    for a in all_adapters():
        state = "installed" if a.available() else f"not installed: uv add 'uaps[{a.extra}]' or pip install 'uaps[{a.extra}]'"
        typer.echo(f"{a.name:<14} {a.title:<20} {state}")


@app.command()
def portability(markdown: bool = typer.Option(False, help="Print the Markdown table used in docs/portability.md.")) -> None:
    """Show how each build target supports each portable feature."""
    from .adapters import FEATURES, all_adapters
    from .adapters.portability import matrix_markdown

    adapters = all_adapters()
    if markdown:
        typer.echo(matrix_markdown(adapters), nl=False)
        return
    typer.echo(f"{'feature':<34}" + "".join(f"{a.name:<15}" for a in adapters))
    for f in FEATURES:
        typer.echo(f"{f:<34}" + "".join(f"{a.support_for(f).value:<15}" for a in adapters))


@app.command()
def build(
    target: str = typer.Option(..., "--target", "-t", help="langgraph, openai-agents, crewai, google-adk, or oracle-agentspec (an export)."),
    path: Optional[Path] = typer.Option(None, "--project"),
    out: Optional[Path] = typer.Option(None, help="Output folder (default: build/<target>)."),
) -> None:
    """Validate, check portability and write a runnable build for one framework."""
    from .adapters import BuildError

    root = _root(path)
    if target == "oracle-agentspec":
        report = run_validate(load_project(root))
        if report.diagnostics.errors:
            for d in report.diagnostics.errors:
                typer.secho(d.format(root), fg="red")
            raise typer.Exit(1)
        from .oracle import write_export

        folder, ex = write_export(load_project(root), out)
        typer.secho(f"✓ exported {len(ex.files)} Agent Spec file(s) to {_rel(folder, root)}", fg="green")
        typer.echo(f"  report: {_rel(folder / 'EXPORT_REPORT.md', root)}")
        return
    adapter = _adapter(target)
    try:
        result = adapter.build(load_project(root), out)
    except BuildError as e:
        for d in e.diagnostics:
            if d.severity is not Severity.INFO:
                typer.secho(d.format(root), fg="red" if d.severity is Severity.ERROR else "yellow")
        typer.secho(f"✗ build for {target} failed: {len(e.diagnostics.errors)} error(s)", fg="red")
        raise typer.Exit(1)
    for d in result.diagnostics:
        if d.severity is not Severity.INFO or d.code == "AS701":
            typer.secho(d.format(root), fg="yellow" if d.severity is Severity.WARNING else None)
    typer.secho(f"✓ built {target} in {_rel(result.out_dir, root)}", fg="green")
    typer.echo(f"  report: {_rel(result.out_dir / 'BUILD_REPORT.md', root)}")
    typer.echo(f"  run:    python {_rel(result.out_dir / 'app.py', root)} '{{...}}'")
    if not adapter.available():
        typer.echo(f"  note: {adapter.title} is not installed here: uv add 'uaps[{adapter.extra}]' or pip install 'uaps[{adapter.extra}]'")


@app.command()
def run(
    ref: Optional[str] = typer.Argument(None, help="agent:<name> or workflow:<name> (default: the entrypoint)."),
    target: str = typer.Option(..., "--target", "-t", help="Framework to run on."),
    input: str = typer.Option("{}", "--input", "-i", help="JSON input."),
    env: Optional[str] = typer.Option(None, help="Environment from the manifest (default: the first one)."),
    yes: bool = typer.Option(False, "--yes", help="Approve every request (trusted local runs only)."),
    no_input: bool = typer.Option(False, "--no-input", help="Deny every approval instead of asking."),
    path: Optional[Path] = typer.Option(None, "--project"),
) -> None:
    """Run an agent or workflow on a framework with the project's real models."""
    from .runtime.context import RunError, approve_all, console_approvals, deny_all

    root = _root(path)
    bundle = load_project(root)
    report = run_validate(bundle)
    if report.errors:
        _fail(ValueError(f"the project has {len(report.errors)} validation error(s); run uaps validate"))
    adapter = _adapter(target)
    if not adapter.available():
        _fail(ValueError(f"{adapter.title} is not installed: uv add 'uaps[{adapter.extra}]' or pip install 'uaps[{adapter.extra}]'"))
    handler = approve_all if yes else deny_all if no_input else console_approvals
    try:
        result = adapter.run(bundle, ref, json.loads(input), environment=env or next(iter(bundle.project.spec.environments), None), approvals=handler)
    except RunError as e:
        _fail(e)
    typer.echo(json.dumps(result.output, indent=2, default=str))


# ---------------------------------------------------------------- evaluate / conformance

def _load_fixtures(path: Path) -> dict:
    """A Python file that may define SCRIPT (or script()), TOOL_OVERRIDES and APPROVALS (or approvals())."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("uaps_fixtures", path)
    if spec is None or spec.loader is None:
        _fail(ValueError(f"cannot load fixtures from {path}"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # the project's own test code, run on the user's request
    out = {}
    script = getattr(mod, "script", None) or getattr(mod, "SCRIPT", None)
    if script is not None:
        out["script"] = script() if callable(script) and not hasattr(script, "next") else script
    if hasattr(mod, "TOOL_OVERRIDES"):
        out["tool_overrides"] = mod.TOOL_OVERRIDES
    approvals = getattr(mod, "approvals", None) or getattr(mod, "APPROVALS", None)
    if approvals is not None:
        out["approvals"] = approvals() if callable(approvals) and not hasattr(approvals, "requests") else approvals
    return out


@app.command()
def evaluate(
    suites: Optional[List[str]] = typer.Argument(None, help="Suite names (default: all)."),
    target: Optional[str] = typer.Option(None, "--target", "-t", help="Build target to run on (default: reference with --fixtures, else the manifest's first target)."),
    fixtures: Optional[Path] = typer.Option(None, help="Python file with SCRIPT, TOOL_OVERRIDES and APPROVALS for offline runs."),
    env: Optional[str] = typer.Option(None, help="Environment from the manifest."),
    output: str = typer.Option("text", "--format", help="text, json or markdown."),
    out: Optional[Path] = typer.Option(None, help="Folder for result files (default: .uaps/results)."),
    baseline: Optional[Path] = typer.Option(None, help="Previous results JSON to compare against (overrides regression.baseline)."),
    yes: bool = typer.Option(False, "--yes", help="Approve every request (trusted local runs only)."),
    path: Optional[Path] = typer.Option(None, "--project"),
) -> None:
    """Run eval suites (stage 7 of the lifecycle). Exit 1 if a gating suite fails."""
    from .evaluation import evaluate as run_eval, markdown, write_reports
    from .runtime.context import approve_all

    root = _root(path)
    bundle = load_project(root)
    report = run_validate(bundle)
    if report.errors:
        _fail(ValueError(f"the project has {len(report.errors)} validation error(s); run uaps validate"))
    kw = _load_fixtures(fixtures) if fixtures else {}
    if yes:
        kw["approvals"] = approve_all
    chosen = target or ("reference" if "script" in kw else (bundle.project.spec.targets[0] if bundle.project.spec.targets else None))
    if chosen is None:
        _fail(ValueError("choose a build target with --target, or pass --fixtures to run offline on the reference target"))
    adapter = _adapter(chosen)
    if not adapter.available():
        _fail(ValueError(f"{adapter.title} is not installed: uv add 'uaps[{adapter.extra}]' or pip install 'uaps[{adapter.extra}]'"))
    unknown = [s for s in (suites or []) if s not in bundle.evals]
    if unknown:
        _fail(ValueError(f"no eval suite named {', '.join(unknown)}; suites: {', '.join(sorted(bundle.evals))}"))
    result = run_eval(bundle, suites or None, target=chosen, baseline=baseline, environment=env or next(iter(bundle.project.spec.environments), None), **kw)
    formats = {n: list(le.doc.spec.report.formats) for n, le in bundle.evals.items()}
    files = write_reports(result, root, formats, out)
    if output == "json":
        typer.echo(json.dumps(result.to_dict(), indent=2, default=str))
    elif output == "markdown":
        typer.echo("\n".join(markdown(s) for s in result.suites))
    else:
        for s in result.suites:
            mark = "✓" if s.passed else "✗"
            typer.secho(f"{mark} {s.suite} ({s.target} on {s.build_target}, {len(s.cases)} run(s)){'' if s.gate else ' [not gating]'}",
                        fg="green" if s.passed else "red")
            for m in s.metrics:
                if m.skipped:
                    typer.echo(f"    - {m.name}: skipped ({m.skipped})")
                else:
                    typer.echo(f"    {'✓' if m.passed else '✗'} {m.name}: mean {m.mean:.3f}, pass rate {m.pass_rate:.0%}" + ("" if m.passed else f" ({'; '.join(m.reasons)})"))
            for r in s.reasons:
                if r.startswith("budget") or r.startswith("baseline"):
                    typer.echo(f"    ! {r}")
        typer.echo("results: " + ", ".join(_rel(f, root) for f in files))
    raise typer.Exit(0 if result.passed else 1)


@app.command()
def conformance(
    target: str = typer.Option(..., "--target", "-t", help="Build target to check."),
    output: str = typer.Option("text", "--format", help="text or json."),
) -> None:
    """Run the conformance suite against a build target (SPECIFICATION.md section 11)."""
    from .conformance import run_conformance

    adapter = _adapter(target)
    if not adapter.available():
        _fail(ValueError(f"{adapter.title} is not installed: uv add 'uaps[{adapter.extra}]' or pip install 'uaps[{adapter.extra}]'"))
    rep = run_conformance(adapter)
    if output == "json":
        typer.echo(json.dumps({"target": rep.target, "passed": rep.passed, "failures": rep.failures(),
                               "scenarios": [r.scenario.name for r in rep.results]}, indent=2))
    else:
        for r in rep.results:
            typer.secho(f"{'✓' if r.passed else '✗'} {r.scenario.name}: {r.scenario.description}", fg=None if r.passed else "red")
            for p in r.problems:
                typer.echo(f"    {p.splitlines()[0]}")
        n = sum(r.passed for r in rep.results)
        typer.secho(f"{target}: {n}/{len(rep.results)} scenarios passed", fg="green" if rep.passed else "red")
    raise typer.Exit(0 if rep.passed else 1)


# ---------------------------------------------------------------- schema

@schema_app.command("export")
def schema_export(out: Path = typer.Argument(Path("schemas-json"), help="Folder to write *.schema.json into.")) -> None:
    """Write every schema as JSON (what gets published at uaps.imbibe.ai/schemas/)."""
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
