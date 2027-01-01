"""UAPS validator.

Pass 1 (JSON Schema per document) runs while loading. This module adds:

* pass 2, structure: names match files and folders, embedded schemas are valid;
* pass 3, cross-references: every reference resolves, approvals only get
  stricter, workflows form a DAG and their expressions point at real, upstream
  steps and declared state, eval suites point at real targets and datasets;
* pass 4, hygiene: inline secrets, undeclared environment variables.

Every rule has a stable code, listed in :data:`uaps.diagnostics.CODES`
and documented in SPECIFICATION.md.
"""
from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

from . import expressions as ex
from .diagnostics import DiagnosticList, Severity
from .graph import ancestors, find_cycle
from .loader import Loaded, ProjectBundle, load_project
from .models import Agent, EvalSuite, Tool, Workflow
from .policy import APPROVAL_ORDER, effective_permissions, policy_denial, resolve_tool
from .refs import Ref, try_parse

BUILTIN_METRICS = {"exact-match", "contains", "regex", "json-schema", "llm-judge", "tool-called"}
JUDGE_METRICS = {"llm-judge"}

SECRET_PATTERNS = [
    ("OpenAI-style key", re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{16,}")),
    ("AWS access key id", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b|\bgithub_pat_[A-Za-z0-9_]{20,}")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
]
ENV_VAR_RE = re.compile(r"\$\{([A-Z_][A-Z0-9_]*)\}")


@dataclass
class ValidationReport:
    bundle: ProjectBundle
    diagnostics: DiagnosticList

    @property
    def ok(self) -> bool:
        return not self.diagnostics.errors

    @property
    def errors(self):
        return self.diagnostics.errors

    @property
    def warnings(self):
        return self.diagnostics.warnings

    def to_dict(self) -> dict[str, Any]:
        root = self.bundle.root
        return {
            "project": str(root),
            "ok": self.ok,
            "errors": len(self.errors),
            "warnings": len(self.warnings),
            "diagnostics": [d.to_dict(root) for d in self.diagnostics],
        }


def validate(path: str | Path | ProjectBundle = ".") -> ValidationReport:
    """Load (if needed) and validate a project. Never raises for project problems."""
    bundle = path if isinstance(path, ProjectBundle) else load_project(path)
    diags = DiagnosticList(list(bundle.diagnostics.items))
    if bundle.manifest is not None:
        _Checker(bundle, diags).run()
    return ValidationReport(bundle, diags)


class _Checker:
    def __init__(self, bundle: ProjectBundle, diags: DiagnosticList):
        self.b = bundle
        self.d = diags
        self.spec = bundle.project.spec
        self.mpath = bundle.manifest.path  # type: ignore[union-attr]

    def run(self) -> None:
        self.check_manifest()
        for a in self.b.agents.values():
            self.check_agent(a)
        for t in self.b.tools.values():
            self.check_tool(t)
        for w in self.b.workflows.values():
            self.check_workflow(w)
        self.check_workflow_recursion()
        for e in self.b.evals.values():
            self.check_eval(e)
        for lp in self.b.pipelines.values():
            self.check_pipeline(lp)
        for ld in self.b.deployments.values():
            self.check_deployment(ld)
        self.check_skills()
        self.check_hygiene()

    # ------------------------------------------------------------ manifest
    def check_manifest(self) -> None:
        for i, pr in enumerate(self.spec.policies):
            r = try_parse(pr)
            if r is None or r.name not in self.b.policies:
                self.d.error("AS224", f"policy {pr!r} not found under {self.spec.paths.policies}/", self.mpath, f"spec/policies/{i}")
        ep = self.spec.entrypoint
        if ep and self.b.resolve(ep) is None:
            self.d.error("AS213", f"entrypoint {ep} does not resolve", self.mpath, "spec/entrypoint")
        for i, srv in enumerate(self.spec.mcp_servers):
            for tname in srv.tool_policies:
                if tname not in srv.allow_tools:
                    self.d.warning("AS222", f"toolPolicies lists {tname!r}, which allowTools does not include", self.mpath, f"spec/mcpServers/{i}/toolPolicies/{tname}")
        for env_name, env in self.spec.environments.items():
            for alias in env.models:
                if alias not in self.spec.models:
                    self.d.error("AS201", f"environment {env_name!r} overrides model alias {alias!r}, which is not declared under spec.models", self.mpath, f"spec/environments/{env_name}/models/{alias}")

    # ------------------------------------------------------------ helpers
    def _model(self, value: Any, file: Path, loc: str) -> None:
        if isinstance(value, str):
            r = try_parse(value)
            if r is None or r.kind != "model" or r.name not in self.spec.models:
                self.d.error("AS201", f"model {value!r} is not declared under spec.models in agent-project.yaml", file, loc)

    def _tool_ref(self, text: str, file: Path, loc: str) -> bool:
        r = try_parse(text)
        if r is None or not r.is_tool:
            self.d.error("AS215", f"{text!r} is not a tool reference", file, loc)
            return False
        if r.kind == "tool":
            if r.name not in self.b.tools:
                self.d.error("AS202", f"tool {r.name!r} not found under {self.spec.paths.tools}/", file, loc)
                return False
            return True
        srv = self.spec.mcp_server(r.server or "")
        if srv is None:
            self.d.error("AS203", f"MCP server {r.server!r} is not declared under spec.mcpServers", file, loc)
            return False
        if r.name not in srv.allow_tools:
            self.d.error("AS204", f"MCP tool {r.name!r} is not in allowTools of server {r.server!r} (tools are denied unless listed)", file, loc)
            return False
        if r.name not in srv.tool_policies:
            self.d.warning("AS221", f"{text} has no toolPolicies entry, so it is treated as sideEffects: external and needs approval", file, loc)
        return True

    def _schema_ok(self, schema: Any, file: Path, loc: str) -> None:
        if schema is None:
            return
        try:
            Draft202012Validator.check_schema(schema)
        except SchemaError as e:
            self.d.error("AS105", f"not a valid JSON Schema: {e.message}", file, loc)

    # ------------------------------------------------------------ agents
    def check_agent(self, la: Loaded[Agent]) -> None:
        a, f = la.doc.spec, la.path
        if la.folder.name != la.name and la.folder.resolve() != (self.b.root / self.spec.paths.agents).resolve():
            self.d.warning("AS101", f"agent {la.name!r} lives in folder {la.folder.name!r}; use agents/{la.name}/agent.yaml", f, "metadata/name")
        ins = a.instructions
        if hasattr(ins, "file"):
            if not (la.folder / ins.file).is_file():  # type: ignore[union-attr]
                self.d.error("AS210", f"instructions file {ins.file!r} not found next to agent.yaml", f, "spec/instructions/file")  # type: ignore[union-attr]
        elif hasattr(ins, "prompt"):
            self._prompt(ins.prompt, f, "spec/instructions/prompt")  # type: ignore[union-attr]
        self._model(a.model, f, "spec/model")

        for i, t in enumerate(a.tools):
            loc = f"spec/tools/{i}"
            binding = la.doc.spec.tool_bindings()[i]
            if not self._tool_ref(binding.ref, f, loc + ("/ref" if not isinstance(t, str) else "")):
                continue
            net = effective_permissions(self.b, la.doc).network
            rb = Ref.parse(binding.ref)
            if net is not None and rb.kind == "tool" and rb.name in self.b.tools:
                impl = self.b.tools[rb.name].doc.spec.implementation
                if hasattr(impl, "http"):
                    import urllib.parse

                    from .runtime.tools import host_allowed

                    host = urllib.parse.urlsplit(impl.http.url.split("{")[0] if "://{" in impl.http.url else impl.http.url).hostname or ""  # type: ignore[union-attr]
                    if host and not host_allowed(host, list(net.allow)):
                        self.d.warning("AS223", f"tool {rb.name!r} calls {host}, which agent {la.name!r} does not allow in permissions.network.allow; calls will fail with NETWORK_DENIED", f, loc)
            rt_ = resolve_tool(self.b, la.doc, binding)
            if rt_ is not None:
                denied = policy_denial(self.b, la.doc, binding.ref, rt_.side_effects)
                if denied:
                    self.d.error("AS225", f"agent {la.name!r} binds {binding.ref}, but {denied}", f, loc)
            if binding.approval:
                r = Ref.parse(binding.ref)
                own = "never"
                if r.kind == "tool":
                    own = self.b.tools[r.name].doc.spec.effective_approval
                else:
                    pol = self.spec.mcp_server(r.server or "").tool_policies.get(r.name)  # type: ignore[union-attr]
                    own = pol.approval or "never" if pol else "never"
                if APPROVAL_ORDER[binding.approval] < APPROVAL_ORDER[own]:
                    self.d.error("AS220", f"approval {binding.approval!r} is looser than the tool's own {own!r}; bindings can only make approval stricter", f, loc + "/approval")

        for i, pr in enumerate(a.policies):
            r = try_parse(pr)
            if r is None or r.name not in self.b.policies:
                self.d.error("AS224", f"policy {pr!r} not found under {self.spec.paths.policies}/", f, f"spec/policies/{i}")

        for i, s in enumerate(a.skills):
            r = try_parse(s)
            if r is None or r.name not in self.b.skills:
                self.d.error("AS205", f"skill {s!r} not found under {self.spec.paths.skills}/ or in the manifest's skills", f, f"spec/skills/{i}")

        for i, h in enumerate(a.handoffs):
            if not isinstance(h, str):
                continue
            r = try_parse(h)
            if r is None or r.name not in self.b.agents:
                self.d.error("AS206", f"handoff target {h!r} not found", f, f"spec/handoffs/{i}")
            elif r.name == la.name:
                self.d.error("AS214", "an agent cannot hand off to itself", f, f"spec/handoffs/{i}")

        for i, k in enumerate(a.knowledge):
            r = try_parse(k)
            if r is None or r.name not in self.b.pipelines:
                self.d.error("AS209", f"pipeline {k!r} not found under {self.spec.paths.pipelines}/", f, f"spec/knowledge/{i}")
        if a.memory and a.memory.long_term and a.memory.long_term.store:
            r = try_parse(a.memory.long_term.store)
            if r is None or r.name not in self.b.pipelines:
                self.d.error("AS209", f"pipeline {a.memory.long_term.store!r} not found under {self.spec.paths.pipelines}/", f, "spec/memory/longTerm/store")

        self._schema_ok(a.input, f, "spec/input")
        self._schema_ok(a.output, f, "spec/output")

    def _prompt(self, text: str, file: Path, loc: str) -> None:
        r = try_parse(text)
        p = self.b.prompts.get(r.name) if r else None
        if p is None:
            self.d.error("AS208", f"prompt {text!r} not found under {self.spec.paths.prompts}/", file, loc)
        elif r and r.version and p.version != r.version:
            have = f"version {p.version}" if p.version else "no version in its frontmatter"
            self.d.error("AS208", f"{text} asks for version {r.version}, but {p.path.name} has {have}", file, loc)

    # ------------------------------------------------------------ tools
    def check_tool(self, lt: Loaded[Tool]) -> None:
        t, f = lt.doc.spec, lt.path
        if lt.path.stem != lt.name and lt.folder.name != lt.name:
            self.d.warning("AS101", f"tool {lt.name!r} should live in {self.spec.paths.tools}/{lt.name}.yaml", f, "metadata/name")
        impl = t.implementation
        if hasattr(impl, "python"):
            mod = impl.module_path  # type: ignore[union-attr]
            if not (self.b.root / mod).is_file() and not (lt.folder / mod).is_file():
                self.d.error("AS211", f"implementation file {mod!r} not found (paths are relative to the project root)", f, "spec/implementation/python")
        self._schema_ok(t.input, f, "spec/input")
        self._schema_ok(t.output, f, "spec/output")

    # ------------------------------------------------------------ workflows
    def check_workflow(self, lw: Loaded[Workflow]) -> None:
        w, f = lw.doc.spec, lw.path
        if lw.path.stem != lw.name:
            self.d.warning("AS101", f"workflow {lw.name!r} should live in {self.spec.paths.workflows}/{lw.name}.yaml", f, "metadata/name")
        self._schema_ok(w.input, f, "spec/input")
        if w.output:
            self._schema_ok(w.output.schema_, f, "spec/output/schema")
        ids: dict[str, int] = {}
        for i, s in enumerate(w.steps):
            if s.id in ids:
                self.d.error("AS300", f"step id {s.id!r} is used twice", f, f"spec/steps/{i}/id")
            ids.setdefault(s.id, i)
        for i, s in enumerate(w.steps):
            for j, n in enumerate(s.needs):
                if n not in ids:
                    self.d.error("AS301", f"step {s.id!r} needs unknown step {n!r}", f, f"spec/steps/{i}/needs/{j}")
                elif n == s.id:
                    self.d.error("AS302", f"step {s.id!r} needs itself", f, f"spec/steps/{i}/needs/{j}")
        cycle = find_cycle({s.id: [n for n in s.needs if n != s.id] for s in w.steps})
        if cycle:
            self.d.error("AS302", "steps depend on each other in a cycle: " + " -> ".join(cycle), f, "spec/steps")
            return  # upstream analysis is meaningless with a cycle

        input_props = set((w.input or {}).get("properties", {}) or {})
        has_input_props = bool(w.input and "properties" in w.input)
        state_keys = set(w.state)
        writers: dict[str, set[str]] = {}
        for s in w.steps:
            for k in s.writes:
                writers.setdefault(k, set()).add(s.id)

        for i, s in enumerate(w.steps):
            base = f"spec/steps/{i}"
            up = ancestors(w, s.id)
            self._step_target(s, f, base)
            for k in s.writes:
                if k not in state_keys:
                    self.d.error("AS305", f"step {s.id!r} writes state key {k!r}, which spec.state does not declare", f, f"{base}/writes/{k}")
            checks: list[tuple[str, Any, set[str]]] = [
                ("with", s.with_, up),
                ("when", s.when, up),
                ("writes", s.writes, up | {s.id}),
            ]
            if s.loop:
                checks.append(("loop/until", s.loop.until, up | {s.id}))
            for loc, value, allowed in checks:
                if value is None:
                    continue
                self._expressions(value, f, f"{base}/{loc}", allowed, ids, state_keys, writers, input_props, has_input_props, s.id)
            self._step_inputs(s, f, base)
        if w.output:
            self._expressions(w.output.from_, f, "spec/output/from", set(ids), ids, state_keys, writers, input_props, has_input_props, None)

    def _step_target(self, s, f: Path, base: str) -> None:
        if s.type == "agent" and s.agent:
            r = try_parse(s.agent)
            if r is None or r.name not in self.b.agents:
                self.d.error("AS206", f"agent {s.agent!r} not found", f, f"{base}/agent")
        elif s.type == "tool" and s.tool:
            self._tool_ref(s.tool, f, f"{base}/tool")
        elif s.type == "workflow" and s.workflow:
            r = try_parse(s.workflow)
            if r is None or r.name not in self.b.workflows:
                self.d.error("AS207", f"workflow {s.workflow!r} not found", f, f"{base}/workflow")
        elif s.type == "human" and s.human:
            self._schema_ok(s.human.input_schema, f, f"{base}/human/inputSchema")

    def _target_input(self, s) -> dict[str, Any] | None:
        r = try_parse(s.target) if s.target else None
        if r is None:
            return None
        if r.kind == "agent" and r.name in self.b.agents:
            return self.b.agents[r.name].doc.spec.input
        if r.kind == "tool" and r.name in self.b.tools:
            return self.b.tools[r.name].doc.spec.input
        if r.kind == "workflow" and r.name in self.b.workflows:
            return self.b.workflows[r.name].doc.spec.input
        return None  # MCP tools: schema known only at run time

    def _step_inputs(self, s, f: Path, base: str) -> None:
        schema = self._target_input(s)
        if not schema or not isinstance(schema.get("properties"), dict):
            return
        props: dict[str, Any] = schema["properties"]
        extra_ok = schema.get("additionalProperties", False) not in (False, None)
        for k, v in s.with_.items():
            if k not in props:
                if not extra_ok:
                    self.d.error("AS307", f"step {s.id!r} passes {k!r}, which {s.target} does not declare in its input schema", f, f"{base}/with/{k}")
                continue
            if not ex.is_expression(v) and isinstance(props[k], dict):
                try:
                    errs = list(Draft202012Validator(props[k]).iter_errors(v))
                except SchemaError:
                    errs = []
                for e in errs[:1]:
                    self.d.error("AS309", f"value for {k!r} does not match {s.target}'s input schema: {e.message}", f, f"{base}/with/{k}")
        for req in schema.get("required", []) or []:
            if req not in s.with_:
                self.d.warning("AS308", f"{s.target} requires {req!r}, which step {s.id!r} does not pass", f, f"{base}/with")

    def _expressions(self, value, f, loc, allowed_steps, ids, state_keys, writers, input_props, has_input_props, step_id) -> None:
        for text in ex.iter_strings(value):
            for body in ex.find(text):
                try:
                    node = ex.parse(body)
                except ex.ExpressionError as e:
                    code = "AS312" if ("unknown root" in str(e) or "unknown function" in str(e)) else "AS303"
                    self.d.error(code, f"${{{{{body}}}}}: {e}", f, loc)
                    continue
                for p in ex.paths(node):
                    self._path(p, f, loc, allowed_steps, ids, state_keys, writers, input_props, has_input_props, step_id)

    def _path(self, p: ex.Path, f, loc, allowed_steps, ids, state_keys, writers, input_props, has_input_props, step_id) -> None:
        segs = p.segments
        if p.root == "steps":
            if not segs:
                return
            sid = segs[0]
            if sid not in ids:
                self.d.error("AS304", f"{p.dotted()}: no step {sid!r} in this workflow", f, loc)
            elif sid not in allowed_steps:
                where = f"step {step_id!r}" if step_id else "here"
                self.d.error("AS304", f"{p.dotted()}: step {sid!r} is not upstream of {where}; add it to needs", f, loc)
            elif len(segs) > 1 and segs[1] not in ("output", "status"):
                self.d.error("AS304", f"{p.dotted()}: a step exposes only .output and .status", f, loc)
        elif p.root == "state":
            if not segs:
                return
            key = segs[0]
            if key not in state_keys:
                self.d.error("AS305", f"{p.dotted()}: state key {key!r} is not declared in spec.state", f, loc)
            elif step_id is not None and not (writers.get(key, set()) & allowed_steps):
                self.d.warning("AS311", f"{p.dotted()} is read by step {step_id!r}, but no upstream step writes it", f, loc)
        elif p.root == "workflow":
            if segs[:1] != ("input",):
                self.d.error("AS312", f"{p.dotted()}: the workflow root exposes only workflow.input", f, loc)
            elif len(segs) > 1 and has_input_props and segs[1] not in input_props:
                self.d.warning("AS306", f"{p.dotted()}: {segs[1]!r} is not declared in the workflow's input schema", f, loc)
        elif p.root == "loop" and step_id is not None:
            if segs[:1] not in ((), ("iteration",)):
                self.d.error("AS312", f"{p.dotted()}: the loop root exposes only loop.iteration", f, loc)

    def check_workflow_recursion(self) -> None:
        edges: dict[str, list[str]] = {}
        for name, lw in self.b.workflows.items():
            edges[name] = [Ref.parse(s.workflow).name for s in lw.doc.spec.steps if s.type == "workflow" and s.workflow and try_parse(s.workflow)]
        cycle = find_cycle(edges)
        if cycle:
            lw = self.b.workflows[cycle[0]]
            self.d.error("AS310", "workflows call each other in a cycle: " + " -> ".join(cycle), lw.path, "spec/steps")

    # ------------------------------------------------------------ evals
    def check_eval(self, le: Loaded[EvalSuite]) -> None:
        e, f = le.doc.spec, le.path
        if le.folder.name != le.name:
            self.d.warning("AS101", f"eval suite {le.name!r} should live in {self.spec.paths.evals}/{le.name}/eval.yaml", f, "metadata/name")
        r = try_parse(e.target)
        if r is None or self.b.resolve(r) is None:
            code = {"agent": "AS206", "tool": "AS202", "mcp": "AS203", "workflow": "AS207", "skill": "AS205", "prompt": "AS208", "pipeline": "AS209"}.get(r.kind if r else "", "AS215")
            sev = Severity.ERROR
            self.d.add(code, sev, f"eval target {e.target!r} does not resolve", f, "spec/target")
        if r is not None and r.kind in ("skill", "prompt", "pipeline", "mcp"):
            self.d.warning("AS215", f"the built-in runner evaluates agent:, workflow: and tool: targets; {r.kind}: targets need a runner plugin that supports them", f, "spec/target")
        for i, m in enumerate(e.metrics):
            loc = f"spec/metrics/{i}"
            if m.runner == "builtin":
                if m.metric_name not in BUILTIN_METRICS:
                    self.d.error("AS401", f"unknown built-in metric {m.metric!r}; built-ins are {', '.join('builtin/' + x for x in sorted(BUILTIN_METRICS))}", f, loc + "/metric")
                if m.metric_name in JUDGE_METRICS and m.judge is None:
                    self.d.error("AS402", f"{m.metric} needs a judge model", f, loc)
            elif m.runner != e.runner:
                self.d.warning("AS404", f"{m.metric} is computed by the {m.runner!r} runner, but the suite runner is {e.runner!r}; install the {m.runner} runner plugin or the metric is skipped", f, loc + "/metric")
            if m.judge is not None:
                self._model(m.judge, f, loc + "/judge")
        self._dataset(le)
        self._requirements(le)

    def _dataset(self, le: Loaded[EvalSuite]) -> None:
        e, f = le.doc.spec, le.path
        path = le.folder / e.dataset.path
        if not path.is_file():
            self.d.error("AS212", f"dataset {e.dataset.path!r} not found next to eval.yaml", f, "spec/dataset/path")
            return
        try:
            cases = load_dataset(path, e.dataset.format)
        except ValueError as err:
            self.d.error("AS405", str(err), path)
            return
        fields = e.dataset.fields
        seen: set[str] = set()
        for n, case in enumerate(cases, start=1):
            if not isinstance(case, dict) or fields.input not in case:
                self.d.error("AS405", f"case {n} has no {fields.input!r} field", path)
                continue
            cid = case.get(fields.id)
            if cid is not None:
                if str(cid) in seen:
                    self.d.error("AS406", f"case id {cid!r} appears more than once", path)
                seen.add(str(cid))

    def _requirements(self, le: Loaded[EvalSuite]) -> None:
        if not le.doc.spec.covers:
            return
        known = requirement_ids(self.b)
        for i, req in enumerate(le.doc.spec.covers):
            if req not in known:
                self.d.warning("AS403", f"requirement {req} is not mentioned in any file under {self.spec.lifecycle.specs}/", le.path, f"spec/covers/{i}")

    # ------------------------------------------------------------ skills
    def check_pipeline(self, lp: Loaded[Any]) -> None:
        f, s = lp.path, lp.doc.spec
        if lp.path.stem != lp.name:
            self.d.warning("AS101", f"pipeline {lp.name!r} is in {lp.path.name}; name the file {lp.name}.yaml", f, "metadata/name")
        for i, src in enumerate(s.sources):
            if not any(p.is_file() for p in self.b.root.glob(src.path)):
                self.d.warning("AS226", f"source {src.path!r} matches no files", f, f"spec/sources/{i}/path")
        if s.index.type == "embedding":
            if not s.index.model:
                self.d.error("AS227", "an embedding index needs index.model, an embedding model profile", f, "spec/index")
            else:
                self._model(s.index.model, f, "spec/index/model")

    def check_deployment(self, ld: Loaded[Any]) -> None:
        f, s = ld.path, ld.doc.spec
        if ld.path.stem != ld.name:
            self.d.warning("AS101", f"deployment {ld.name!r} is in {ld.path.name}; name the file {ld.name}.yaml", f, "metadata/name")
        targets = self.spec.targets
        if targets and s.target != "reference" and s.target not in targets:
            self.d.warning("AS703", f"{s.target} is not in the manifest's targets ({', '.join(targets)})", f, "spec/target")
        if s.environment and s.environment not in self.spec.environments:
            self.d.error("AS228", f"environment {s.environment!r} is not defined under spec.environments in the manifest", f, "spec/environment")
        if s.approvals == "approve-all":
            self.d.warning("AS229", "approvals: approve-all lets the service run every write and external tool without a human; use it only for trusted, internal deployments", f, "spec/approvals")

    def check_skills(self) -> None:
        for la in self.b.agents.values():
            bound = {b.ref for b in la.doc.spec.tool_bindings()}
            for i, s in enumerate(la.doc.spec.skills):
                r = try_parse(s)
                skill = self.b.skills.get(r.name) if r else None
                if not skill or not skill.frontmatter:
                    continue
                for need in skill.frontmatter.required_tools():
                    if need not in bound:
                        self.d.warning("AS600", f"skill {skill.name!r} says it needs {need}, which agent {la.name!r} does not bind", la.path, f"spec/skills/{i}")

    # ------------------------------------------------------------ hygiene
    def check_hygiene(self) -> None:
        defined_vars: set[str] = set()
        listed_secrets: set[str] = set()
        for env in self.spec.environments.values():
            defined_vars |= set(env.variables)
            listed_secrets |= set(env.secrets)
        for doc in self.b.documents():
            for loc, s in _strings(doc.raw):
                for label, pat in SECRET_PATTERNS:
                    if pat.search(s):
                        self.d.error("AS500", f"this looks like an inline {label}; reference it as secret:NAME instead", doc.path, loc)
                        break
                if self.spec.environments:
                    for var in ENV_VAR_RE.findall(s):
                        if var not in defined_vars:
                            self.d.warning("AS501", f"${{{var}}} is not defined in any environment's variables", doc.path, loc)
                if s.startswith("secret:") and self.spec.environments and s not in listed_secrets:
                    self.d.warning("AS502", f"{s} is not listed in any environment's secrets", doc.path, loc)


def _strings(value: Any, loc: str = "") -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    if isinstance(value, str):
        out.append((loc, value))
    elif isinstance(value, dict):
        for k, v in value.items():
            out.extend(_strings(v, f"{loc}/{k}" if loc else str(k)))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            out.extend(_strings(v, f"{loc}/{i}" if loc else str(i)))
    return out


def load_dataset(path: Path, fmt: str = "jsonl") -> list[Any]:
    """Read eval cases from JSONL, CSV or YAML. Raises ValueError with a line number."""
    text = path.read_text(encoding="utf-8")
    if fmt == "jsonl":
        cases = []
        for n, line in enumerate(text.splitlines(), start=1):
            if not line.strip():
                continue
            try:
                cases.append(json.loads(line))
            except json.JSONDecodeError as e:
                raise ValueError(f"line {n} is not valid JSON: {e.msg}") from e
        return cases
    if fmt == "csv":
        return list(csv.DictReader(text.splitlines()))
    data = yaml.safe_load(text)
    if isinstance(data, dict) and "cases" in data:
        data = data["cases"]
    if not isinstance(data, list):
        raise ValueError("a YAML dataset must be a list of cases (or a mapping with a 'cases' list)")
    return data


def requirement_ids(bundle: ProjectBundle) -> set[str]:
    spec = bundle.project.spec
    specs_dir = bundle.root / spec.lifecycle.specs
    pat = re.compile(spec.lifecycle.requirement_id_pattern)
    found: set[str] = set()
    if specs_dir.is_dir():
        for p in specs_dir.rglob("*.md"):
            found |= set(pat.findall(p.read_text(encoding="utf-8", errors="replace")))
    return found
