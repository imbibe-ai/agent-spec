"""Permission and approval rules (SPECIFICATION.md, "Permissions and approvals")."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from .refs import Ref

if TYPE_CHECKING:
    from .loader import Loaded, ProjectBundle
    from .models import Agent, ToolBinding

APPROVAL_ORDER = {"never": 0, "first-use": 1, "always": 2}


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
    require = set(agent.spec.permissions.require_approval_for)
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
