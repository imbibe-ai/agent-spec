from __future__ import annotations

from typing import Literal, Union

from pydantic import Field

from .base import Number, Document, JsonSchema, SpecModel
from .project import Approval, SideEffects


class PythonImplementation(SpecModel):
    python: str

    @property
    def module_path(self) -> str:
        return self.python.rsplit(":", 1)[0]

    @property
    def function(self) -> str:
        return self.python.rsplit(":", 1)[1]


class HttpCall(SpecModel):
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"]
    url: str
    auth: str | None = None


class HttpImplementation(SpecModel):
    http: HttpCall


class ToolAnnotations(SpecModel):
    read_only_hint: bool | None = None
    destructive_hint: bool | None = None
    idempotent_hint: bool | None = None
    open_world_hint: bool | None = None


class Retries(SpecModel):
    max: int = 0
    backoff: Literal["none", "linear", "exponential"] = "exponential"


class ToolError(SpecModel):
    code: str
    description: str
    retryable: bool = False


class ToolSpecBody(SpecModel):
    description: str
    implementation: Union[PythonImplementation, HttpImplementation]
    input: JsonSchema
    output: JsonSchema | None = None
    side_effects: SideEffects
    approval: Approval | None = None
    annotations: ToolAnnotations | None = None
    timeout_seconds: Number = 30
    retries: Retries | None = None
    errors: list[ToolError] = Field(default_factory=list)

    @property
    def effective_approval(self) -> Approval:
        """The tool's own rule. Pure and read-only tools default to ``never``."""
        return self.approval or "never"


class Tool(Document):
    kind: Literal["Tool"] = "Tool"
    spec: ToolSpecBody
