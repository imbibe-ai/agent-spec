"""Export to, and import from, Oracle's Open Agent Specification (Agent Spec) JSON (SPECIFICATION.md §8.5).

Agent Spec describes agents, tools, LLM configs and flows as JSON components
(``component_type``, ``id``, ``name`` …) that runtimes such as WayFlow, LangGraph
and AutoGen load through Oracle's ``pyagentspec``. UAPS maps onto it like this:

- Agent → ``Agent`` (system prompt, LLM config, tools, inputs and outputs), or a ``Swarm``
  when the agent hands off to others (local agents, and ``A2AAgent`` for A2A handoffs).
- Model profile → ``OpenAiConfig``, ``OllamaConfig``, ``VllmConfig`` or ``OpenAiCompatibleConfig``.
- Tool → ``ServerTool`` (Python), ``RemoteTool`` (HTTP) or ``MCPTool`` (with its transport).
  Approval rules other than ``never`` become ``requires_confirmation``.
- Workflow → ``Flow``: steps become ``AgentNode``, ``ToolNode``, ``FlowNode`` and
  ``InputMessageNode`` in dependency order, joined by control-flow edges; ``with`` values that are
  a single reference become data-flow edges and literals become input defaults.

What Agent Spec has no field for (guardrails, limits, memory, policies, ``when``, ``loop``,
``onError``, expressions that are more than one reference) is listed in the export report and
kept in each component's ``metadata.uaps``, so ``uaps import oracle-agentspec`` restores the
UAPS documents exactly. Secret values are never written; ``api_key`` is left out.
"""
from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from ._version import __version__
from .loader import Loaded, ProjectBundle
from .policy import resolved_tools
from .refs import try_parse

AGENTSPEC_VERSION = "25.4.1"
NEWER_VERSION = "25.4.2"  # Swarm, A2AAgent and requires_confirmation arrived in 25.4.2
_NS = uuid.UUID("9b5b1d6c-3c1e-4f0a-9d7e-5a2f4c8e1b00")
_REF = re.compile(r"^\$\{\{\s*([^}]+?)\s*\}\}$")
_PROVIDER_URLS = {
    "anthropic": "https://api.anthropic.com/v1/",
    "google": "https://generativelanguage.googleapis.com/v1beta/openai/",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
    "mistral": "https://api.mistral.ai/v1/",
    "groq": "https://api.groq.com/openai/v1/",
}


@dataclass
class Export:
    files: dict[str, dict[str, Any]] = field(default_factory=dict)  # relative path -> component JSON
    lossy: list[dict[str, str]] = field(default_factory=list)  # {"component", "feature", "detail"}

    def note(self, component: str, feature: str, detail: str) -> None:
        self.lossy.append({"component": component, "feature": feature, "detail": detail})


def _id(*parts: str) -> str:
    return str(uuid.uuid5(_NS, "/".join(parts)))


def _base(ctype: str, cid: str, name: str, description: str | None = None, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"component_type": ctype, "id": cid, "name": name, "description": description, "metadata": metadata or {}}


def _raw(ld: Loaded[Any]) -> Any:
    return yaml.safe_load(ld.path.read_text(encoding="utf-8"))


def properties(schema: dict[str, Any] | None, single: str = "output") -> list[dict[str, Any]]:
    """JSON Schema → Agent Spec properties: one per top-level property of an object, else one named ``single``."""
    if not schema:
        return []
    if schema.get("type") == "object" and isinstance(schema.get("properties"), dict):
        return [{"title": k, **v} for k, v in schema["properties"].items()]
    return [{"title": single, **schema}]


def schema_from(props: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not props:
        return None
    return {"type": "object", "properties": {p["title"]: {k: v for k, v in p.items() if k != "title"} for p in props}}


# ------------------------------------------------------------------ export

class _Exporter:
    def __init__(self, bundle: ProjectBundle, environment: str | None):
        self.b = bundle
        self.env = environment
        self.out = Export()
        self.proj = bundle.name

    # ---- LLM configs
    def llm(self, model: Any, owner: str) -> dict[str, Any]:
        from .runtime.env import resolve_model

        alias = model if isinstance(model, str) else None
        try:
            cfg = resolve_model(self.b, model, self.env)
        except Exception as e:  # noqa: BLE001 - recorded, export goes on
            self.out.note(owner, "model", f"could not resolve {model!r}: {e}")
            return {**_base("OpenAiConfig", _id(self.proj, "llm", str(model)), str(model)), "model_id": str(model)}
        name = try_parse(alias).name if alias and try_parse(alias) else cfg.model
        meta = {"uaps": {"provider": cfg.provider, "alias": alias}}
        base = _base("OpenAiConfig", _id(self.proj, "llm", alias or cfg.model), name, metadata=meta)
        p = cfg.parameters
        gen = {k: p[k] for k in ("temperature", "top_p", "max_tokens") if k in p}
        if gen:
            base["default_generation_parameters"] = gen
        if "${" in cfg.model:
            self.out.note(owner, "model", f"model id {cfg.model} has an unset variable; pass --env to fill it")
        if cfg.provider == "openai":
            d = {**base, "model_id": cfg.model}
            if cfg.endpoint:
                d["url"] = cfg.endpoint
            return d
        if cfg.provider in ("ollama", "vllm"):
            url = cfg.endpoint or ("http://localhost:11434" if cfg.provider == "ollama" else "")
            if not url:
                self.out.note(owner, "model", "a vllm profile needs an endpoint; url is empty")
            return {**base, "component_type": "OllamaConfig" if cfg.provider == "ollama" else "VllmConfig", "model_id": cfg.model, "url": url}
        url = cfg.endpoint or _PROVIDER_URLS.get(cfg.provider, "")
        if not url:
            self.out.note(owner, "model", f"no OpenAI-compatible URL known for provider {cfg.provider!r}; set endpoint in the profile")
        return {**base, "component_type": "OpenAiCompatibleConfig", "model_id": cfg.model, "url": url, "provider": cfg.provider}

    # ---- tools
    def tool(self, la: Loaded[Any], rt: Any) -> dict[str, Any] | None:
        confirm = rt.approval != "never"
        owner = f"agent {la.name}"
        if rt.kind == "mcp":
            server = self.b.project.spec.mcp_server(rt.server or "")
            if server is None:
                return None
            if server.transport == "stdio":
                transport = {**_base("StdioTransport", _id(self.proj, "mcp", server.name), server.name), "command": server.command or "", "args": list(server.args)}
            else:
                transport = {**_base("StreamableHTTPTransport", _id(self.proj, "mcp", server.name), server.name), "url": server.url or ""}
                if server.auth:
                    self.out.note(owner, "mcp.auth", f"server {server.name} authentication is not exported; configure it in the runtime")
            return {**_base("MCPTool", _id(self.proj, "tool", rt.ref), rt.name, metadata={"uaps": {"ref": rt.ref, "sideEffects": rt.side_effects, "approval": rt.approval}}),
                    "inputs": [], "outputs": [], "requires_confirmation": confirm, "client_transport": transport}
        r = try_parse(rt.ref)
        if r is None or r.kind != "tool" or r.name not in self.b.tools:
            self.out.note(owner, "tool", f"{rt.ref} is a runtime tool with no Agent Spec equivalent; left out")
            return None
        lt = self.b.tools[r.name]
        s = lt.doc.spec
        meta = {"uaps": {"ref": rt.ref, "approval": rt.approval, "document": _raw(lt)}}
        d = {**_base("ServerTool", _id(self.proj, "tool", rt.ref), lt.name, s.description, meta),
             "inputs": properties(s.input, "input"), "outputs": properties(s.output), "requires_confirmation": confirm}
        if hasattr(s.implementation, "http"):
            h = s.implementation.http
            # UAPS fills {name} from the arguments; Agent Spec templates use {{name}}
            d.update(component_type="RemoteTool", url=re.sub(r"(?<!\{)\{(\w+)\}(?!\})", r"{{\1}}", h.url), http_method=h.method)
            if h.auth:
                self.out.note(f"tool {lt.name}", "http.auth", "the tool's auth secret is not exported; add the header in the runtime")
        return d

    # ---- agents
    def agent(self, la: Loaded[Any]) -> dict[str, Any]:
        s = la.doc.spec
        owner = f"agent {la.name}"
        tools = [t for rt in resolved_tools(self.b, la) if (t := self.tool(la, rt)) is not None]
        for feature, present in (("guardrails", s.guardrails), ("memory", s.memory), ("knowledge", s.knowledge), ("skills", s.skills),
                                 ("policies", s.policies), ("permissions", s.permissions.model_dump(exclude_defaults=True))):
            if present:
                self.out.note(owner, feature, "no Agent Spec field; kept in metadata.uaps")
        prompt = self.b.instructions_text(la) or ""
        raw = _raw(la)
        inputs = properties(s.input, "input")
        # Agent Spec passes an agent's inputs through {{placeholders}} in its system prompt; UAPS passes them
        # as the user message. Add the placeholders the prompt lacks, and record them so import can remove them.
        missing = [p["title"] for p in inputs if not re.search(r"\{\{\s*%s\s*\}\}" % re.escape(p["title"]), prompt)]
        appendix = ("\n\n## Input\n" + "".join(f"- {n}: {{{{{n}}}}}\n" for n in missing)) if missing else ""
        meta: dict[str, Any] = {"uaps": {"document": raw}}
        if appendix:
            meta["uaps"]["inputAppendix"] = appendix
        return {**_base("Agent", _id(self.proj, "agent", la.name), la.name, s.role, meta),
                "inputs": inputs, "outputs": properties(s.output),
                "llm_config": self.llm(s.model, owner), "system_prompt": prompt + appendix, "tools": tools, "toolboxes": [],
                "human_in_the_loop": True}

    def a2a_agent(self, card: str) -> dict[str, Any]:
        url = card.split("/.well-known/", 1)[0]
        host = re.sub(r"\W+", "_", url.split("://", 1)[-1]).strip("_")
        return {**_base("A2AAgent", _id(self.proj, "a2a", card), f"remote_{host}", metadata={"uaps": {"card": card}}),
                "inputs": [], "outputs": [], "agent_url": url,
                "connection_config": _base("A2AConnectionConfig", _id(self.proj, "a2a-conn", card), f"remote_{host}_connection")}

    def agentic(self, la: Loaded[Any]) -> dict[str, Any]:
        """The agent, or a Swarm rooted at it when it hands off."""
        first = self.agent(la)
        if not la.doc.spec.handoffs:
            return first
        rels: list[list[dict[str, Any]]] = []
        built = {la.name: first}
        queue, seen = [la], {la.name}
        while queue:
            cur = queue.pop(0)
            src = built[cur.name]
            for h in cur.doc.spec.agent_handoffs():
                r = try_parse(h)
                if r is None or r.name not in self.b.agents:
                    continue
                if r.name not in built:
                    built[r.name] = self.agent(self.b.agents[r.name])
                rels.append([src, built[r.name]])
                if r.name not in seen:
                    seen.add(r.name)
                    queue.append(self.b.agents[r.name])
            for card in cur.doc.spec.a2a_handoffs():
                rels.append([src, self.a2a_agent(card)])
        return {**_base("Swarm", _id(self.proj, "swarm", la.name), f"{la.name}_team", la.doc.spec.role, {"uaps": {"agent": la.name}}),
                "inputs": first["inputs"], "outputs": first["outputs"], "first_agent": first, "relationships": rels, "handoff": "optional"}

    # ---- workflows
    def flow(self, lw: Loaded[Any]) -> dict[str, Any]:
        s = lw.doc.spec
        wid = f"workflow {lw.name}"
        node = lambda ctype, key, name, **kw: {**_base(ctype, _id(self.proj, "flow", lw.name, key), name), "branches": ["next"], **kw}  # noqa: E731
        step_ids = {st.id for st in s.steps}
        start_name = next(n for n in ("start", "flow_start", "uaps_start") if n not in step_ids)
        end_name = next(n for n in ("end", "flow_end", "uaps_end") if n not in step_ids)
        start_inputs = properties(s.input, "input")
        used = set(re.findall(r"workflow\.input\.([A-Za-z_][A-Za-z0-9_]*)", json.dumps(_raw(lw).get("spec", {}))))
        start_inputs += [{"title": n} for n in sorted(used - {p["title"] for p in start_inputs})]
        start = node("StartNode", "node:start", start_name, inputs=start_inputs)
        start["outputs"] = start["inputs"]
        nodes: dict[str, dict[str, Any]] = {}
        order = _topo(s.steps)
        writers = {k: (st.id, v) for st in s.steps for k, v in st.writes.items()}
        outputs_of: dict[str, list[dict[str, Any]]] = {"__start__": start["outputs"]}

        def source(expr: Any, where: str) -> tuple[str, str] | None:
            """The (node, output) a single-reference expression reads, following state writes."""
            m = _REF.match(expr) if isinstance(expr, str) else None
            if not m:
                return None
            path = m.group(1).split(".")
            if path[:2] == ["workflow", "input"] and len(path) == 3:
                return "__start__", path[2]
            if path[0] == "steps" and len(path) >= 3 and path[2] == "output":
                outs = [o["title"] for o in outputs_of.get(path[1], [])]
                if len(path) == 4 and path[3] in outs:
                    return path[1], path[3]
                if len(outs) == 1 and len(path) in (3, 4):
                    if len(path) == 4:
                        self.out.note(f"{wid} at {where}", "output", f"{expr!r} reads {path[3]}, which Agent Spec exposes as {outs[0]}")
                    return path[1], outs[0]
            if path[0] == "state" and len(path) == 2 and path[1] in writers:
                return source(writers[path[1]][1], where)
            return None

        data_edges: list[tuple[str, str, str, str]] = []
        for st in order:
            meta: dict[str, Any] = {"uaps": {"step": st.model_dump(by_alias=True, exclude_defaults=True, mode="json")}}
            for feature in ("when", "loop", "on_error", "timeout_seconds"):
                if getattr(st, feature):
                    self.out.note(f"{wid} step {st.id}", feature, "no Agent Spec equivalent; kept in metadata.uaps")
            def node_inputs(expected: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
                """Inputs for the node: the component's own (if it declares them), each fed by its ``with`` value."""
                props = {p["title"]: dict(p) for p in expected} if expected is not None else {k: {"title": k} for k in st.with_}
                for k, v in st.with_.items():
                    if k not in props:
                        if expected:
                            self.out.note(f"{wid} step {st.id}", "with", f"with.{k} is not an input of the component; left out")
                        elif expected is not None:
                            self.out.note(f"{wid} step {st.id}", "with", f"with.{k}: the agent has no input schema, so Agent Spec cannot pass it")
                        continue
                    src = source(v, st.id)
                    if src:
                        data_edges.append((src[0], src[1], st.id, k))
                    elif isinstance(v, str) and "${{" in v:
                        props[k].setdefault("type", "string")
                        self.out.note(f"{wid} step {st.id}", "expression", f"with.{k} = {v!r} is not a single reference; the input is left unconnected")
                    else:
                        props[k]["default"] = v
                return list(props.values())

            key = f"step:{st.id}"
            if st.type == "agent":
                r = try_parse(st.agent or "")
                la = self.b.agents.get(r.name) if r else None
                comp = self.agentic(la) if la else None
                outs = list(comp["outputs"]) if comp else []
                n = node("AgentNode", key, st.id, agent=comp, inputs=node_inputs(list(comp["inputs"]) if comp else []), outputs=outs)
            elif st.type == "tool":
                r = try_parse(st.tool or "")
                tool = None
                for la in self.b.agents.values():
                    for rt in resolved_tools(self.b, la):
                        if rt.ref == st.tool:
                            tool = self.tool(la, rt)
                            break
                    if tool:
                        break
                if tool is None and r and r.kind == "tool" and r.name in self.b.tools:
                    lt = self.b.tools[r.name]
                    tool = {**_base("ServerTool", _id(self.proj, "tool", st.tool or ""), lt.name, lt.doc.spec.description,
                                    {"uaps": {"ref": st.tool, "document": _raw(lt)}}),
                            "inputs": properties(lt.doc.spec.input, "input"), "outputs": properties(lt.doc.spec.output), "requires_confirmation": False}
                outs = list(tool["outputs"]) if tool else []
                n = node("ToolNode", key, st.id, tool=tool, inputs=node_inputs(list(tool["inputs"]) if tool else []), outputs=outs)
            elif st.type == "workflow":
                r = try_parse(st.workflow or "")
                sub = self.flow(self.b.workflows[r.name]) if r and r.name in self.b.workflows else None
                outs = list(sub["outputs"]) if sub else []
                n = node("FlowNode", key, st.id, subflow=sub, inputs=node_inputs(list(sub["inputs"]) if sub else []), outputs=outs)
            elif st.type == "remote-agent" and st.remote_agent:
                comp = self.a2a_agent(st.remote_agent.card)
                outs = [{"title": "output"}]
                inputs = node_inputs()
                comp["outputs"] = outs
                comp["inputs"] = [{"title": i["title"]} for i in inputs]
                n = node("AgentNode", key, st.id, agent=comp, inputs=inputs, outputs=outs)
            else:  # human
                h = st.human
                outs = [{"title": "user_input", "type": "string", "description": "Input provided by the user"}]
                n = node("InputMessageNode", key, st.id, message=h.prompt if h else "", inputs=node_inputs(), outputs=outs)
                if h and h.kind == "approve":
                    self.out.note(f"{wid} step {st.id}", "human.approve", "exported as an input message; Agent Spec has no approve-or-reject step")
            n["metadata"] = meta
            nodes[st.id] = n
            outputs_of[st.id] = outs

        end_outputs: list[dict[str, Any]] = []
        out_schema = (s.output.schema_ if s.output else None) or {}
        for k, v in (s.output.from_.items() if s.output else []):
            src = source(v, "end")
            prop = {"title": k, **(out_schema.get("properties", {}).get(k, {}))}
            end_outputs.append(prop)
            if src:
                data_edges.append((src[0], src[1], "__end__", k))
            else:
                self.out.note(wid, "output", f"output {k} = {v!r} is not a single reference; left unconnected")
        end = {**_base("EndNode", _id(self.proj, "flow", lw.name, "node:end"), end_name), "inputs": end_outputs, "outputs": end_outputs,
               "branches": [], "branch_name": "next"}
        ids = {"__start__": start, "__end__": end, **nodes}
        chain = [start] + [nodes[st.id] for st in order] + [end]
        control = [{**_base("ControlFlowEdge", _id(self.proj, "flow", lw.name, "c", a["name"], b["name"]), f"{a['name']}_to_{b['name']}"),
                    "from_node": a, "from_branch": None, "to_node": b} for a, b in zip(chain, chain[1:])]
        data = [{**_base("DataFlowEdge", _id(self.proj, "flow", lw.name, "d", sn, so, dn, di), f"{sn.strip('_')}_{so}_to_{dn.strip('_')}_{di}"),
                 "source_node": ids[sn], "source_output": so, "destination_node": ids[dn], "destination_input": di}
                for sn, so, dn, di in data_edges if sn in ids and dn in ids]
        if len(order) > 1 and any(len([x for x in s.steps if not x.needs]) > 1 for _ in [0]):
            self.out.note(wid, "parallel", "independent steps run one after another in the exported flow")
        return {**_base("Flow", _id(self.proj, "flow", lw.name), lw.name, lw.doc.metadata.description, {"uaps": {"document": _raw(lw)}}),
                "inputs": start["inputs"], "outputs": end_outputs, "start_node": start, "nodes": chain,
                "control_flow_connections": control, "data_flow_connections": data}


def _topo(steps: list[Any]) -> list[Any]:
    done: list[Any] = []
    names: set[str] = set()
    pending = list(steps)
    while pending:
        ready = [s for s in pending if set(s.needs) <= names] or pending[:1]
        for s in ready:
            done.append(s)
            names.add(s.id)
            pending.remove(s)
    return done


def finalize(component: dict[str, Any]) -> dict[str, Any]:
    """Hoist components that appear more than once into ``$referenced_components`` and set agentspec_version."""
    counts: dict[str, int] = {}

    def count(x: Any) -> None:
        if isinstance(x, dict):
            if "component_type" in x and "id" in x:
                counts[x["id"]] = counts.get(x["id"], 0) + 1
                if counts[x["id"]] > 1:
                    return
            for v in x.values():
                count(v)
        elif isinstance(x, list):
            for v in x:
                count(v)

    count(component)
    shared: dict[str, Any] = {}

    def hoist(x: Any, top: bool = False) -> Any:
        if isinstance(x, dict):
            if not top and "component_type" in x and counts.get(x.get("id", ""), 0) > 1:
                if x["id"] not in shared:
                    shared[x["id"]] = None  # reserve, then fill (handles nesting)
                    shared[x["id"]] = {k: hoist(v) for k, v in x.items()}
                return {"$component_ref": x["id"]}
            return {k: hoist(v) for k, v in x.items()}
        if isinstance(x, list):
            return [hoist(v) for v in x]
        return x

    out = hoist(component, top=True)
    if shared:
        out["$referenced_components"] = shared
    text = json.dumps(out)
    newer = '"Swarm"' in text or '"A2AAgent"' in text or '"requires_confirmation": true' in text
    out["agentspec_version"] = NEWER_VERSION if newer else AGENTSPEC_VERSION
    return out


def export_project(bundle: ProjectBundle, environment: str | None = None) -> Export:
    env = environment or next(iter(bundle.project.spec.environments), None)
    ex = _Exporter(bundle, env)
    for la in bundle.agents.values():
        ex.out.files[f"agents/{la.name}.json"] = finalize(ex.agentic(la))
    for lw in bundle.workflows.values():
        ex.out.files[f"flows/{lw.name}.json"] = finalize(ex.flow(lw))
    # dedupe notes (an agent exported inside several flows is noted once)
    seen, uniq = set(), []
    for n in ex.out.lossy:
        key = tuple(n.values())
        if key not in seen:
            seen.add(key)
            uniq.append(n)
    ex.out.lossy = uniq
    return ex.out


def write_export(bundle: ProjectBundle, out_dir: Path | None = None, environment: str | None = None) -> tuple[Path, Export]:
    import shutil

    out = out_dir or bundle.root / bundle.project.spec.paths.build / "oracle-agentspec"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    ex = export_project(bundle, environment)
    for rel, comp in ex.files.items():
        p = out / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(comp, indent=2) + "\n", encoding="utf-8")
    ep = bundle.project.spec.entrypoint
    r = try_parse(ep) if ep else None
    entry = f"agents/{r.name}.json" if r and r.kind == "agent" else f"flows/{r.name}.json" if r and r.kind == "workflow" else None
    report = {"uaps": __version__, "project": bundle.name, "agentspecVersion": sorted({c["agentspec_version"] for c in ex.files.values()}),
              "entrypoint": entry, "files": sorted(ex.files), "notExported": ex.lossy}
    (out / "export-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    lines = [f"# Agent Spec export: {bundle.name}", "", f"Exported by uaps {__version__}. Entrypoint: `{entry}`.", "",
             "Load a file with Oracle's SDK: `AgentSpecDeserializer().from_json(open(path).read())`.", ""]
    if ex.lossy:
        lines += ["## Not carried by Agent Spec", "", "These are kept in `metadata.uaps`, so `uaps import oracle-agentspec` restores them, "
                  "but an Agent Spec runtime does not apply them.", "", "| Component | Feature | Detail |", "|---|---|---|"]
        lines += [f"| {n['component']} | {n['feature']} | {n['detail']} |" for n in ex.lossy]
    else:
        lines.append("Everything the project uses has an Agent Spec equivalent.")
    (out / "EXPORT_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out, ex


# ------------------------------------------------------------------ import

def _resolve_refs(comp: dict[str, Any]) -> dict[str, Any]:
    shared = comp.get("$referenced_components", {})

    def walk(x: Any) -> Any:
        if isinstance(x, dict):
            if set(x) == {"$component_ref"}:
                return walk(shared[x["$component_ref"]])
            return {k: walk(v) for k, v in x.items() if k != "$referenced_components"}
        if isinstance(x, list):
            return [walk(v) for v in x]
        return x

    return walk(comp)


_API = "uaps.imbibe.ai/v1alpha1"


def _slug(s: str) -> str:
    s = re.sub(r"[^a-z0-9-]+", "-", s.lower()).strip("-")
    return s or "component"


class _Importer:
    def __init__(self) -> None:
        self.files: dict[str, Any] = {}  # relative path -> YAML document or text
        self.models: dict[str, Any] = {}
        self.mcp: dict[str, Any] = {}
        self.notes: list[str] = []

    def put(self, rel: str, doc: Any) -> None:
        self.files.setdefault(rel, doc)

    def llm(self, c: dict[str, Any]) -> str:
        u = (c.get("metadata") or {}).get("uaps") or {}
        alias = try_parse(u["alias"]) if u.get("alias") else None
        name = alias.name if alias else _slug(c.get("name") or "default")
        provider = {"OpenAiConfig": "openai", "OllamaConfig": "ollama", "VllmConfig": "vllm"}.get(c["component_type"]) or u.get("provider") or c.get("provider") or "openai"
        profile: dict[str, Any] = {"provider": provider, "model": c.get("model_id", "")}
        if c.get("url") and c["component_type"] != "OpenAiConfig":
            profile["endpoint"] = c["url"]
        gen = c.get("default_generation_parameters") or {}
        if gen:
            profile["parameters"] = {k: v for k, v in gen.items() if v is not None}
        self.models.setdefault(name, profile)
        return f"model:{name}"

    def tool(self, c: dict[str, Any]) -> str | None:
        u = (c.get("metadata") or {}).get("uaps") or {}
        ct = c["component_type"]
        if ct == "MCPTool":
            t = c["client_transport"]
            server = _slug(t.get("name") or "server")
            entry = {"name": server, "transport": "stdio", "command": t.get("command", ""), "args": t.get("args", [])} if t["component_type"].startswith("Stdio") \
                else {"name": server, "transport": "streamable-http", "url": t.get("url", "")}
            if c.get("requires_confirmation"):
                entry["toolPolicies"] = {c["name"]: {"sideEffects": u.get("sideEffects", "external"), "approval": u.get("approval", "always")}}
            prev = self.mcp.setdefault(server, entry)
            allow = prev.setdefault("allowTools", [])
            if c["name"] not in allow:
                allow.append(c["name"])
            if prev is not entry and "toolPolicies" in entry:
                prev.setdefault("toolPolicies", {}).update(entry["toolPolicies"])
            return u.get("ref") or f"mcp:{server}/{c['name']}"
        name = _slug(c["name"])
        if u.get("document"):
            self.put(f"tools/{name}.yaml", u["document"])
            return u.get("ref") or f"tool:{name}"
        schema = schema_from(c.get("inputs") or []) or {"type": "object", "properties": {}}
        spec: dict[str, Any] = {"description": c.get("description") or c["name"], "input": schema,
                                "sideEffects": "external" if c.get("requires_confirmation") or ct == "RemoteTool" else "read"}
        if spec["sideEffects"] == "external":
            spec["approval"] = "always" if c.get("requires_confirmation") else "never"
        out = schema_from(c.get("outputs") or [])
        if out:
            spec["output"] = out
        if ct == "RemoteTool":
            url = re.sub(r"\{\{\s*(\w+)\s*\}\}", r"{\1}", c.get("url", ""))
            spec["implementation"] = {"http": {"method": c.get("http_method", "GET").upper(), "url": url}}
        else:
            mod = name.replace("-", "_")
            spec["implementation"] = {"python": f"tools/{mod}.py:{mod}"}
            args = ", ".join(p["title"] for p in c.get("inputs") or [])
            self.put(f"tools/{mod}.py", f'"""Imported from Agent Spec ({ct}); the runtime supplied this tool. Implement it here."""\n\n\n'
                                        f"def {mod}({args}):\n    raise NotImplementedError({c['name']!r})\n")
            note = f"tool {c['name']}: {ct} has no implementation in Agent Spec; wrote a stub in tools/{mod}.py"
            if note not in self.notes:
                self.notes.append(note)
        self.put(f"tools/{name}.yaml", {"apiVersion": _API, "kind": "Tool", "metadata": {"name": name}, "spec": spec})
        return f"tool:{name}"

    def agent(self, c: dict[str, Any], handoffs: list[Any] | None = None) -> str:
        u = (c.get("metadata") or {}).get("uaps") or {}
        if c["component_type"] == "A2AAgent":
            return u.get("card") or c["agent_url"].rstrip("/") + "/.well-known/agent-card.json"
        if c["component_type"] == "Swarm":
            first = c["first_agent"]
            rels = c.get("relationships") or []
            by_src: dict[str, list[dict[str, Any]]] = {}
            for src, dst in rels:
                by_src.setdefault(src["id"], []).append(dst)
            agents = {first["id"]: first, **{d["id"]: d for _, d in rels}, **{s["id"]: s for s, _ in rels}}
            for aid, a in agents.items():
                if a["component_type"] == "Agent":
                    self.agent(a, by_src.get(aid, []))
            return f"agent:{_slug(first['name'])}"
        name = _slug(c["name"])
        tools = [t for t in (self.tool(x) for x in c.get("tools") or []) if t]
        for tb in c.get("toolboxes") or []:
            self.notes.append(f"agent {c['name']}: toolbox {tb.get('name')} is not imported; bind its tools by name")
        model = self.llm(c["llm_config"])
        hs = []
        for h in handoffs or []:
            ref = self.agent(h) if h["component_type"] == "A2AAgent" else f"agent:{_slug(h['name'])}"
            hs.append({"a2a": ref} if h["component_type"] == "A2AAgent" else ref)
        prompt = c.get("system_prompt", "")
        if u.get("inputAppendix") and prompt.endswith(u["inputAppendix"]):
            prompt = prompt[: -len(u["inputAppendix"])]
        if u.get("document"):
            doc = u["document"]
            ins = doc.get("spec", {}).get("instructions", {})
            if isinstance(ins, dict) and "file" in ins:
                self.put(f"agents/{name}/{ins['file']}", prompt)
            elif isinstance(ins, dict) and "prompt" in ins:
                doc["spec"]["instructions"] = {"text": prompt}
            self.put(f"agents/{name}/agent.yaml", doc)
            return f"agent:{name}"
        spec: dict[str, Any] = {"role": c.get("description") or c["name"], "instructions": {"text": prompt}, "model": model}
        if tools:
            spec["tools"] = tools
        if hs:
            spec["handoffs"] = hs
        i, o = schema_from(c.get("inputs") or []), schema_from(c.get("outputs") or [])
        if i:
            spec["input"] = i
        if o:
            spec["output"] = o
        rel = f"agents/{name}/agent.yaml"
        prev = self.files.get(rel)
        if isinstance(prev, dict):  # the same agent seen in a flow and in a swarm: keep the union of handoffs
            for h in hs:
                if h not in prev["spec"].setdefault("handoffs", []):
                    prev["spec"]["handoffs"].append(h)
        self.put(rel, {"apiVersion": _API, "kind": "Agent", "metadata": {"name": name}, "spec": spec})
        return f"agent:{name}"

    def flow(self, c: dict[str, Any]) -> str:
        u = (c.get("metadata") or {}).get("uaps") or {}
        name = _slug(c["name"])
        for n in c.get("nodes") or []:  # import what the nodes run
            if n["component_type"] == "AgentNode" and n.get("agent") and n["agent"]["component_type"] != "A2AAgent":
                self.agent(n["agent"])
            elif n["component_type"] == "ToolNode" and n.get("tool"):
                self.tool(n["tool"])
            elif n["component_type"] == "FlowNode" and n.get("subflow"):
                self.flow(n["subflow"])
        if u.get("document"):
            self.put(f"workflows/{name}.yaml", u["document"])
            return f"workflow:{name}"
        by_id = {n["id"]: n for n in c.get("nodes") or []}
        nxt = {e["from_node"]["id"]: e["to_node"]["id"] for e in c.get("control_flow_connections") or []}
        incoming: dict[str, dict[str, str]] = {}
        for e in c.get("data_flow_connections") or []:
            src = e["source_node"]
            expr = "${{ workflow.input.%s }}" % e["source_output"] if src["component_type"] == "StartNode" \
                else "${{ steps.%s.output.%s }}" % (_slug(src["name"]), e["source_output"])
            incoming.setdefault(e["destination_node"]["id"], {})[e["destination_input"]] = expr
        steps, prev = [], None
        cur = c["start_node"]["id"]
        seen: set[str] = set()
        out_from: dict[str, str] = {}
        while cur in by_id and cur not in seen:
            seen.add(cur)
            n = by_id[cur]
            ct = n["component_type"]
            sid = _slug(n["name"])
            with_ = dict(incoming.get(cur, {}))
            for p in n.get("inputs") or []:
                if p["title"] not in with_ and "default" in p:
                    with_[p["title"]] = p["default"]
            step: dict[str, Any] | None = None
            if ct == "AgentNode":
                a = n["agent"]
                if a["component_type"] == "A2AAgent":
                    step = {"id": sid, "type": "remote-agent", "remoteAgent": {"card": self.agent(a)}}
                else:
                    step = {"id": sid, "type": "agent", "agent": self.agent(a)}
            elif ct == "ToolNode":
                step = {"id": sid, "type": "tool", "tool": self.tool(n["tool"])}
            elif ct == "FlowNode":
                step = {"id": sid, "type": "workflow", "workflow": self.flow(n["subflow"])}
            elif ct == "InputMessageNode":
                step = {"id": sid, "type": "human", "human": {"kind": "input", "prompt": n.get("message") or "Input needed"}}
            elif ct == "EndNode":
                out_from = incoming.get(cur, {})
            elif ct != "StartNode":
                self.notes.append(f"flow {c['name']}: {ct} {n['name']!r} is not imported")
            if step:
                if with_:
                    step["with"] = with_
                if prev:
                    step["needs"] = [prev]
                steps.append(step)
                prev = sid
            cur = nxt.get(cur, "")
        spec: dict[str, Any] = {"steps": steps}
        i = schema_from(c.get("inputs") or [])
        if i:
            spec["input"] = i
        if out_from:
            spec["output"] = {"from": out_from}
            o = schema_from(c.get("outputs") or [])
            if o:
                spec["output"]["schema"] = o
        self.put(f"workflows/{name}.yaml", {"apiVersion": _API, "kind": "Workflow", "metadata": {"name": name}, "spec": spec})
        return f"workflow:{name}"

    def component(self, c: dict[str, Any]) -> str:
        ct = c.get("component_type")
        if ct == "Flow":
            return self.flow(c)
        if ct in ("Agent", "Swarm"):
            return self.agent(c)
        raise ValueError(f"cannot import an Agent Spec {ct}; import an Agent, Swarm or Flow")


def import_components(components: list[dict[str, Any]], dest: Path, *, name: str | None = None) -> tuple[list[Path], list[str]]:
    """Write a UAPS project for Agent Spec components into ``dest``. Returns the files written and notes."""
    imp = _Importer()
    entry = None
    for c in components:
        ref = imp.component(_resolve_refs(c))
        entry = entry or ref
    dest.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    manifest_path = dest / "agent-project.yaml"
    if not manifest_path.exists():
        pname = _slug(name or dest.name)
        spec: dict[str, Any] = {"entrypoint": entry, "models": imp.models or {"default": {"provider": "openai", "model": "set-me"}}}
        if imp.mcp:
            spec["mcpServers"] = list(imp.mcp.values())
        spec = {"uaps": f">={'.'.join(__version__.split('.')[:2])}", **spec}
        imp.files["agent-project.yaml"] = {"apiVersion": _API, "kind": "Project", "metadata": {"name": pname, "version": "0.1.0"}, "spec": spec}
    else:
        existing = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
        espec = existing.get("spec", {}) if isinstance(existing, dict) else {}
        models = {k: v for k, v in imp.models.items() if k not in (espec.get("models") or {})}
        servers = [s for s in imp.mcp.values() if s["name"] not in {x.get("name") for x in espec.get("mcpServers") or []}]
        if models or servers:
            imp.notes.append("agent-project.yaml exists; add these model profiles and MCP servers to it: "
                             + json.dumps({"models": models, "mcpServers": servers}))
    for rel, doc in imp.files.items():
        p = dest / rel
        if p.exists() and rel != "agent-project.yaml":
            imp.notes.append(f"{rel} exists; left as it was")
            continue
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(doc if isinstance(doc, str) else yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding="utf-8")
        written.append(p)
    return written, imp.notes


def read_components(path: Path) -> list[dict[str, Any]]:
    """Agent Spec components from a JSON or YAML file, or every such file in a folder (reports skipped)."""
    files = sorted(p for p in path.rglob("*") if p.suffix in (".json", ".yaml", ".yml") and not p.name.startswith("export-report")) if path.is_dir() else [path]
    out = []
    for p in files:
        text = p.read_text(encoding="utf-8")
        data = json.loads(text) if p.suffix == ".json" else yaml.safe_load(text)
        if isinstance(data, dict) and "component_type" in data:
            out.append(data)
    return out
