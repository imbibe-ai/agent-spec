"""Permission and approval rules (SPECIFICATION.md, "Permissions and approvals")."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from .refs import Ref

if TYPE_CHECKING:
    from .loader import Loaded, ProjectBundle
    from .models import Agent, Policy, ToolBinding
    from .models.agent import Guardrail, Permissions

APPROVAL_ORDER = {"never": 0, "first-use": 1, "always": 2}
SIDE_EFFECT_ORDER = {"none": 0, "read": 1, "write": 2, "external": 3}


def policies_for(bundle: "ProjectBundle", agent: "Agent") -> list["Policy"]:
    """The manifest's policies, then the agent's own, in order; unknown references are skipped (the validator reports them)."""
    refs = list(bundle.project.spec.policies) if bundle.manifest else []
    refs += [r for r in agent.spec.policies if r not in refs]
    out = []
    for ref in refs:
        name = ref.split(":", 1)[1] if ":" in ref else ref
        lp = bundle.policies.get(name)
        if lp is not None:
            out.append(lp.doc)
    return out


def _min(*vals: "float | int | None") -> "float | int | None":
    present = [v for v in vals if v is not None]
    return min(present) if present else None


def _intersect(*lists: "list[str] | None") -> "list[str] | None":
    """None means "not restricted"; otherwise keep what every list allows (``*`` allows anything)."""
    out: list[str] | None = None
    for lst in lists:
        if lst is None:
            continue
        if out is None:
            out = list(lst)
        elif "*" in out:
            out = list(lst)
        elif "*" not in lst:
            out = [x for x in out if x in lst]
    return out


def effective_permissions(bundle: "ProjectBundle", agent: "Agent") -> "Permissions":
    """The agent's permissions tightened by every policy that applies to it (SPECIFICATION.md §5.4)."""
    from .models.agent import FilesystemPermissions, Limits, NetworkPermissions, Permissions

    pols = [p.spec.permissions for p in policies_for(bundle, agent) if p.spec.permissions is not None]
    own = agent.spec.permissions
    if not pols:
        return own
    every = [own] + pols
    require: list[str] = []
    for p in every:
        for c in p.require_approval_for:
            if c not in require:
                require.append(c)
    allow = _intersect(*[p.network.allow if p.network is not None else None for p in every])
    reads = _intersect(*[p.filesystem.read if p.filesystem is not None else None for p in every])
    writes = _intersect(*[p.filesystem.write if p.filesystem is not None else None for p in every])
    lims = [p.limits for p in every if p.limits is not None]
    limits = Limits(max_tool_calls=_min(*[l.max_tool_calls for l in lims]), max_tokens_per_run=_min(*[l.max_tokens_per_run for l in lims]),
                    timeout_seconds=_min(*[l.timeout_seconds for l in lims])) if lims else None
    fs = FilesystemPermissions(read=reads or [], write=writes or []) if reads is not None or writes is not None else None
    return Permissions(network=NetworkPermissions(allow=allow) if allow is not None else None, filesystem=fs,
                       require_approval_for=require, limits=limits)


def effective_guardrails(bundle: "ProjectBundle", agent: "Agent") -> list["Guardrail"]:
    """The agent's guardrails, then each policy's, without duplicates."""
    out = list(agent.spec.guardrails)
    seen = {(g.name, g.stage) for g in out}
    for p in policies_for(bundle, agent):
        for g in p.spec.guardrails:
            if (g.name, g.stage) not in seen:
                out.append(g)
                seen.add((g.name, g.stage))
    return out


def policy_denial(bundle: "ProjectBundle", agent: "Agent", ref: str, side_effects: str) -> str | None:
    """Why a policy forbids this agent to bind ``ref``, or ``None``."""
    r = Ref.parse(ref)
    for p in policies_for(bundle, agent):
        t = p.spec.tools
        if t is None:
            continue
        for d in t.deny:
            if d == str(r) or (r.kind == "mcp" and d == f"mcp:{r.server}/*"):
                return f"policy {p.metadata.name!r} denies {ref}"
        if t.max_side_effects and SIDE_EFFECT_ORDER[side_effects] > SIDE_EFFECT_ORDER[t.max_side_effects]:
            return f"policy {p.metadata.name!r} allows side effects up to {t.max_side_effects}, and {ref} is {side_effects}"
    return None


def stricter(a: str | None, b: str | None) -> str:
    """The stricter of two approval rules (``None`` counts as ``never``)."""
    a, b = a or "never", b or "never"
    return a if APPROVAL_ORDER[a] >= APPROVAL_ORDER[b] else b


@dataclass(frozen=True)
class ResolvedTool:
    """One tool binding of one agent, with every rule applied."""

    ref: str
    kind: str  # "native" or "mcp"
    name: str
    server: str | None
    side_effects: str  # none | read | write | external
    declared_side_effects: bool
    tool_approval: str  # the tool's (or MCP policy's) own rule
    approval: str  # effective rule after the agent binding and requireApprovalFor


def resolve_tool(bundle: "ProjectBundle", agent: "Agent", binding: "ToolBinding") -> ResolvedTool | None:
    """Apply the approval rules to one binding. ``None`` if the reference does not resolve."""
    r = Ref.parse(binding.ref)
    require = set(effective_permissions(bundle, agent).require_approval_for)
    if r.kind == "tool":
        tool = bundle.tools.get(r.name)
        if tool is None:
            return None
        side, declared, own = tool.doc.spec.side_effects, True, tool.doc.spec.effective_approval
        server = None
        kind = "native"
    else:
        srv = bundle.project.spec.mcp_server(r.server or "")
        if srv is None:
            return None
        pol = srv.tool_policies.get(r.name)
        side = pol.side_effects if pol else "external"
        declared = pol is not None
        own = (pol.approval if pol and pol.approval else "never")
        server = r.server
        kind = "mcp"
    effective = stricter(own, binding.approval)
    if side in require:
        effective = "always"
    return ResolvedTool(str(r), kind, r.name, server, side, declared, own, effective)


def resolved_tools(bundle: "ProjectBundle", agent: "Loaded[Agent]") -> list[ResolvedTool]:
    out = []
    for b in agent.doc.spec.tool_bindings():
        rt = resolve_tool(bundle, agent.doc, b)
        if rt is not None:
            out.append(rt)
    return out
