"""The Policy kind: reusable rules that tighten what agents may do."""
from __future__ import annotations

from typing import Literal

from pydantic import Field

from .agent import Guardrail, Permissions
from .base import Document, SpecModel


class PolicyTools(SpecModel):
    deny: list[str] = Field(default_factory=list)
    max_side_effects: Literal["none", "read", "write", "external"] | None = None


class PolicySpecBody(SpecModel):
    description: str | None = None
    permissions: Permissions | None = None
    tools: PolicyTools | None = None
    guardrails: list[Guardrail] = Field(default_factory=list)


class Policy(Document):
    kind: Literal["Policy"] = "Policy"
    spec: PolicySpecBody


__all__ = ["Policy", "PolicySpecBody", "PolicyTools"]
