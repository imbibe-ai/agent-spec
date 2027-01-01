from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

PROMPT_SUFFIXES = (".md", ".prompt", ".prompty", ".txt", ".jinja", ".j2")


class Prompt(BaseModel):
    """A prompt file under ``prompts/``: Markdown, Dotprompt (.prompt) or Prompty.

    Agent Spec reads only the optional ``name`` and ``version`` frontmatter keys;
    everything else belongs to the prompt format and is passed through.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    name: str
    path: Path
    version: str | None = None
    format: str
    frontmatter: dict[str, Any] = Field(default_factory=dict)
    template: str = ""
