"""Which portable features a project uses, and whether a target can honour them."""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from ..diagnostics import DiagnosticList
from ..graph import CycleError, levels
from ..loader import ProjectBundle
from ..policy import resolved_tools, effective_guardrails, effective_permissions

if TYPE_CHECKING:
    from .base import Adapter

Use = tuple[Path, str]


def features_used(bundle: ProjectBundle) -> dict[str, list[Use]]:
    used: dict[str, list[Use]] = {}

    def add(feature: str, path: Path, loc: str) -> None:
        used.setdefault(feature, []).append((path, loc))

    for la in bundle.agents.values():
        a, p = la.doc.spec, la.path
        add("agent.instructions", p, "spec/instructions")
        add("agent.model", p, "spec/model")
        for i, b in enumerate(a.tool_bindings()):
            add("agent.tools.mcp" if b.ref.startswith("mcp:") else "agent.tools.native", p, f"spec/tools/{i}")
        if a.output:
            add("agent.structured-output", p, "spec/output")
        for i, h in enumerate(a.handoffs):
            add("agent.handoffs" if isinstance(h, str) else "agent.a2a-handoff", p, f"spec/handoffs/{i}")
        if a.skills:
            add("agent.skills", p, "spec/skills")
        if effective_guardrails(bundle, la.doc):
            add("agent.guardrails", p, "spec/guardrails")
        if a.memory and a.memory.long_term and a.memory.long_term.enabled:
            add("agent.memory.long-term", p, "spec/memory/longTerm")
        if a.knowledge:
            add("agent.knowledge", p, "spec/knowledge")
        if a.a2a and a.a2a.expose:
            add("agent.a2a-expose", p, "spec/a2a")
        if a.strategy == "plan-and-execute":
            add("agent.strategy.plan-and-execute", p, "spec/strategy")
        perms = effective_permissions(bundle, la.doc)
        if perms.limits:
            if perms.limits.max_tool_calls:
                add("limits.max-tool-calls", p, "spec/permissions/limits/maxToolCalls")
            if perms.limits.timeout_seconds:
                add("limits.timeout", p, "spec/permissions/limits/timeoutSeconds")
            if perms.limits.max_tokens_per_run:
                add("limits.max-tokens", p, "spec/permissions/limits/maxTokensPerRun")
        if perms.network is not None:
            add("permissions.network", p, "spec/permissions/network")
        if perms.filesystem is not None:
            add("permissions.filesystem", p, "spec/permissions/filesystem")
        for rt in resolved_tools(bundle, la):
            if rt.approval != "never":
                add("tool.approval", p, "spec/tools")
                break
    for lt in bundle.tools.values():
        if hasattr(lt.doc.spec.implementation, "http"):
            add("tool.http", lt.path, "spec/implementation/http")
    for lw in bundle.workflows.values():
        spec, p = lw.doc.spec, lw.path
        add("workflow.sequential", p, "spec/steps")
        try:
            if any(len(w) > 1 for w in levels(spec)):
                add("workflow.parallel", p, "spec/steps")
        except CycleError:
            pass
        if spec.on_error and spec.on_error.strategy != "fail":
            add("workflow.error-policy", p, "spec/onError")
        for i, s in enumerate(spec.steps):
            loc = f"spec/steps/{i}"
            if s.when:
                add("workflow.conditional", p, loc + "/when")
            if s.loop:
                add("workflow.loop", p, loc + "/loop")
            if s.on_error and s.on_error.strategy != "fail":
                add("workflow.error-policy", p, loc + "/onError")
            feature = {"human": "workflow.human", "workflow": "workflow.subworkflow", "tool": "workflow.tool-step", "remote-agent": "workflow.remote-agent"}.get(s.type)
            if feature:
                add(feature, p, loc)
    return used


def check(adapter: "Adapter", bundle: ProjectBundle) -> DiagnosticList:
    """AS700 for unsupported features (errors), AS701 for emulated ones (info), AS702 for permissions not enforced (warnings)."""
    from .base import Support

    d = DiagnosticList()
    for feature, uses in sorted(features_used(bundle).items()):
        s = adapter.support_for(feature)
        note = adapter.notes.get(feature, "")
        suffix = f": {note}" if note else ""
        for path, loc in uses:
            if s is Support.UNSUPPORTED:
                d.error("AS700", f"{adapter.name} does not support {feature} ({_desc(feature)}){suffix}", path, loc)
            elif s is Support.NOT_ENFORCED:
                d.warning("AS702", f"{adapter.name} cannot enforce {feature} ({_desc(feature)}); it is recorded in the build report{suffix}", path, loc)
        if s is Support.EMULATED:
            path, loc = uses[0]
            d.info("AS701", f"{adapter.name} emulates {feature}{suffix}", path, loc)
    return d


def _desc(feature: str) -> str:
    from .base import FEATURES

    return FEATURES.get(feature, feature)


def matrix_markdown(adapters: list["Adapter"]) -> str:
    """The portability table in docs/portability.md."""
    from .base import FEATURES, Support

    mark = {Support.NATIVE: "native", Support.EMULATED: "emulated", Support.NOT_ENFORCED: "not enforced", Support.UNSUPPORTED: "**no**"}
    head = "| Feature | " + " | ".join(a.title for a in adapters) + " |"
    sep = "|---|" + "---|" * len(adapters)
    rows = [head, sep]
    for f, desc in FEATURES.items():
        rows.append(f"| `{f}` {desc} | " + " | ".join(mark[a.support_for(f)] for a in adapters) + " |")
    notes = []
    for a in adapters:
        if a.notes:
            notes.append(f"\n### {a.title}\n")
            for f, n in a.notes.items():
                notes.append(f"- `{f}`: {n}")
    return "\n".join(rows) + "\n" + "\n".join(notes) + "\n"
