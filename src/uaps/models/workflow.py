from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from .base import Number, Document, JsonSchema, SpecModel


class ErrorPolicy(SpecModel):
    strategy: Literal["fail", "continue", "retry"] = "fail"
    max_retries: int | None = None


class Loop(SpecModel):
    until: str
    max_iterations: int


class RemoteAgent(SpecModel):
    card: str
    skill: str | None = None


class HumanStep(SpecModel):
    prompt: str
    kind: Literal["approve", "input", "review"] = "approve"
    approvers: list[str] = Field(default_factory=list)
    timeout_seconds: Number | None = None
    on_reject: Literal["fail", "skip-dependents"] = "fail"
    input_schema: JsonSchema | None = None


StepType = Literal["agent", "tool", "workflow", "remote-agent", "human"]


class Step(SpecModel):
    id: str
    name: str | None = None
    type: StepType
    needs: list[str] = Field(default_factory=list)
    when: str | None = None
    with_: dict[str, Any] = Field(default_factory=dict, alias="with")
    writes: dict[str, str] = Field(default_factory=dict)
    loop: Loop | None = None
    on_error: ErrorPolicy | None = None
    timeout_seconds: Number | None = None
    agent: str | None = None
    tool: str | None = None
    workflow: str | None = None
    remote_agent: RemoteAgent | None = None
    human: HumanStep | None = None

    @property
    def target(self) -> str | None:
        """The reference this step runs (agent:, tool:/mcp:, workflow:), if any."""
        return {"agent": self.agent, "tool": self.tool, "workflow": self.workflow}.get(self.type)


class WorkflowOutput(SpecModel):
    schema_: JsonSchema | None = Field(default=None, alias="schema")
    from_: dict[str, str] = Field(default_factory=dict, alias="from")


class WorkflowSpecBody(SpecModel):
    input: JsonSchema | None = None
    output: WorkflowOutput | None = None
    state: dict[str, JsonSchema] = Field(default_factory=dict)
    on_error: ErrorPolicy | None = None
    timeout_seconds: Number | None = None
    steps: list[Step]

    def step(self, step_id: str) -> Step | None:
        return next((s for s in self.steps if s.id == step_id), None)


class Workflow(Document):
    kind: Literal["Workflow"] = "Workflow"
    spec: WorkflowSpecBody
