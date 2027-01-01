from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field


class SkillFrontmatter(BaseModel):
    """SKILL.md frontmatter as defined by the Agent Skills standard (agentskills.io).

    Agent Spec does not extend it. Unknown keys are kept, as the standard allows.
    """

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    name: str
    description: str
    license: str | None = None
    compatibility: str | None = None
    metadata: dict[str, str] = Field(default_factory=dict)
    allowed_tools: str | None = Field(default=None, alias="allowed-tools")

    def required_tools(self) -> list[str]:
        """Tool refs from the optional ``agentspec.requires-tools`` metadata hint."""
        return self.metadata.get("agentspec.requires-tools", "").split()


class Skill(BaseModel):
    """A skill as the loader found it: local folder, manifest path, or pinned git source."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    name: str
    origin: str  # "local", "path" or "git"
    folder: Path | None = None
    frontmatter: SkillFrontmatter | None = None
    body: str = ""
    git: str | None = None
    commit: str | None = None
