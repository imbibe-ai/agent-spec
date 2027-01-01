from __future__ import annotations

from typing import Literal

from pydantic import Field

from .base import Document, ModelConfig, SpecModel


class RuntimeConfig(SpecModel):
    python: str | None = None


class Paths(SpecModel):
    agents: str = "agents"
    skills: str = "skills"
    tools: str = "tools"
    workflows: str = "workflows"
    prompts: str = "prompts"
    pipelines: str = "pipelines"
    evals: str = "evals"
    policies: str = "policies"
    deployment: str = "deployment"
    build: str = "build"


class Lifecycle(SpecModel):
    constitution: str = "specs/constitution.md"
    specs: str = "specs"
    requirement_id_pattern: str = "REQ-[0-9]{3,}"


class SkillPathSource(SpecModel):
    path: str


class SkillGitSource(SpecModel):
    git: str
    commit: str
    subdir: str | None = None


class SkillSource(SpecModel):
    name: str
    source: SkillPathSource | SkillGitSource
    sha256: str | None = None


class McpAuth(SpecModel):
    type: Literal["none", "bearer", "oauth"] | None = None
    token: str | None = None


SideEffects = Literal["none", "read", "write", "external"]
Approval = Literal["never", "first-use", "always"]


class McpToolPolicy(SpecModel):
    side_effects: SideEffects
    approval: Approval | None = None


class McpServer(SpecModel):
    name: str
    transport: Literal["stdio", "streamable-http"]
    command: str | None = None
    args: list[str] = Field(default_factory=list)
    url: str | None = None
    protocol_version: str | None = None
    auth: McpAuth | None = None
    allow_tools: list[str] = Field(default_factory=list)
    tool_policies: dict[str, McpToolPolicy] = Field(default_factory=dict)


class Environment(SpecModel):
    variables: dict[str, str] = Field(default_factory=dict)
    secrets: list[str] = Field(default_factory=list)
    models: dict[str, ModelConfig] = Field(default_factory=dict)


Target = Literal["langgraph", "openai-agents", "crewai", "google-adk", "oracle-agentspec"]


class Tracing(SpecModel):
    enabled: bool = True
    exporter: Literal["otlp", "console", "none"] = "console"
    endpoint: str | None = None
    conventions: Literal["opentelemetry-genai"] | None = None
    capture_content: bool = False


class ProjectSpec(SpecModel):
    uaps: str
    policies: list[str] = Field(default_factory=list)
    license: str | None = None
    owners: list[str] = Field(default_factory=list)
    runtime: RuntimeConfig | None = None
    paths: Paths = Field(default_factory=Paths)
    lifecycle: Lifecycle = Field(default_factory=Lifecycle)
    entrypoint: str | None = None
    models: dict[str, ModelConfig] = Field(default_factory=dict)
    skills: list[SkillSource] = Field(default_factory=list)
    mcp_servers: list[McpServer] = Field(default_factory=list)
    environments: dict[str, Environment] = Field(default_factory=dict)
    targets: list[Target] = Field(default_factory=list)
    tracing: Tracing | None = None

    def mcp_server(self, name: str) -> McpServer | None:
        return next((s for s in self.mcp_servers if s.name == name), None)


class Project(Document):
    kind: Literal["Project"] = "Project"
    spec: ProjectSpec
