from __future__ import annotations

from typing import Any, Literal, Union

from pydantic import Field

from .base import Number, Document, JsonSchema, ModelConfig, SpecModel
from .project import Approval


class InstructionsFile(SpecModel):
    file: str


class InstructionsPrompt(SpecModel):
    prompt: str


class InstructionsText(SpecModel):
    text: str


Instructions = Union[InstructionsFile, InstructionsPrompt, InstructionsText]


class ToolBinding(SpecModel):
    ref: str
    approval: Approval | None = None


class A2AHandoff(SpecModel):
    a2a: str


class ConversationMemory(SpecModel):
    enabled: bool = True
    max_turns: int | None = None
    max_tokens: int | None = None


class LongTermMemory(SpecModel):
    enabled: bool = False
    scope: Literal["session", "user", "agent", "global"] | None = None
    store: str | None = None
    retention_days: int | None = None


class Memory(SpecModel):
    conversation: ConversationMemory | None = None
    long_term: LongTermMemory | None = None


class NetworkPermissions(SpecModel):
    allow: list[str] = Field(default_factory=list)


class FilesystemPermissions(SpecModel):
    read: list[str] = Field(default_factory=list)
    write: list[str] = Field(default_factory=list)


class Limits(SpecModel):
    max_tool_calls: int | None = None
    max_tokens_per_run: int | None = None
    timeout_seconds: Number | None = None


DEFAULT_REQUIRE_APPROVAL_FOR: list[str] = ["write", "external"]


class Permissions(SpecModel):
    network: NetworkPermissions | None = None
    filesystem: FilesystemPermissions | None = None
    require_approval_for: list[Literal["read", "write", "external"]] = Field(
        default_factory=lambda: list(DEFAULT_REQUIRE_APPROVAL_FOR)
    )
    limits: Limits | None = None


class Guardrail(SpecModel):
    name: str
    stage: Literal["input", "output", "tool-call"]
    on_fail: Literal["block", "warn", "redact"] = "block"


class A2ASkill(SpecModel):
    model_config = SpecModel.model_config | {"extra": "allow"}
    id: str
    name: str
    description: str
    tags: list[str] = Field(default_factory=list)
    examples: list[str] = Field(default_factory=list)


class A2AExpose(SpecModel):
    expose: bool = False
    skills: list[A2ASkill] = Field(default_factory=list)


class AgentSpecBody(SpecModel):
    role: str
    goal: str | None = None
    responsibilities: list[str] = Field(default_factory=list)
    instructions: Instructions
    model: Union[str, ModelConfig]
    strategy: Literal["single-turn", "tool-loop", "plan-and-execute"] = "tool-loop"
    tools: list[Union[str, ToolBinding]] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    handoffs: list[Union[str, A2AHandoff]] = Field(default_factory=list)
    memory: Memory | None = None
    knowledge: list[str] = Field(default_factory=list)
    input: JsonSchema | None = None
    output: JsonSchema | None = None
    permissions: Permissions = Field(default_factory=Permissions)
    guardrails: list[Guardrail] = Field(default_factory=list)
    policies: list[str] = Field(default_factory=list)
    a2a: A2AExpose | None = None

    def tool_bindings(self) -> list[ToolBinding]:
        """Every tool binding in one shape, whether written as a string or an object."""
        return [ToolBinding(ref=t) if isinstance(t, str) else t for t in self.tools]

    def agent_handoffs(self) -> list[str]:
        return [h for h in self.handoffs if isinstance(h, str)]

    def a2a_handoffs(self) -> list[str]:
        return [h.a2a for h in self.handoffs if isinstance(h, A2AHandoff)]


class Agent(Document):
    kind: Literal["Agent"] = "Agent"
    spec: AgentSpecBody


__all__ = [
    "Agent", "AgentSpecBody", "ToolBinding", "A2AHandoff", "Instructions", "InstructionsFile",
    "InstructionsPrompt", "InstructionsText", "Permissions", "Memory", "Guardrail", "Limits",
]
_ = Any
