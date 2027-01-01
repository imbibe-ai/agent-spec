"""Typed references: ``agent:researcher``, ``mcp:github/create_issue``, ``prompt:summarize@1.2.0``."""
from __future__ import annotations

import re
from dataclasses import dataclass

REF_KINDS = ("agent", "tool", "mcp", "skill", "workflow", "prompt", "model", "pipeline", "policy")

_NAME = r"[a-z0-9]+(?:-[a-z0-9]+)*"
_PATTERNS = {
    "agent": re.compile(rf"^agent:(?P<name>{_NAME})$"),
    "tool": re.compile(rf"^tool:(?P<name>{_NAME})$"),
    "mcp": re.compile(rf"^mcp:(?P<server>{_NAME})/(?P<name>[A-Za-z0-9_.-]+)$"),
    "skill": re.compile(rf"^skill:(?P<name>{_NAME})$"),
    "workflow": re.compile(rf"^workflow:(?P<name>{_NAME})$"),
    "prompt": re.compile(rf"^prompt:(?P<name>{_NAME})(?:@(?P<version>[0-9A-Za-z.+-]+))?$"),
    "model": re.compile(rf"^model:(?P<name>{_NAME})$"),
    "pipeline": re.compile(rf"^pipeline:(?P<name>{_NAME})$"),
    "policy": re.compile(rf"^policy:(?P<name>{_NAME})$"),
}


class RefError(ValueError):
    pass


@dataclass(frozen=True)
class Ref:
    kind: str
    name: str
    server: str | None = None  # mcp only
    version: str | None = None  # prompt only

    @classmethod
    def parse(cls, text: str) -> "Ref":
        if not isinstance(text, str) or ":" not in text:
            raise RefError(f"not a reference: {text!r}")
        kind = text.split(":", 1)[0]
        pat = _PATTERNS.get(kind)
        if pat is None:
            raise RefError(f"unknown reference kind {kind!r} in {text!r}")
        m = pat.match(text)
        if not m:
            raise RefError(f"malformed {kind} reference {text!r}")
        g = m.groupdict()
        return cls(kind=kind, name=g["name"], server=g.get("server"), version=g.get("version"))

    def __str__(self) -> str:
        if self.kind == "mcp":
            return f"mcp:{self.server}/{self.name}"
        if self.kind == "prompt" and self.version:
            return f"prompt:{self.name}@{self.version}"
        return f"{self.kind}:{self.name}"

    @property
    def is_tool(self) -> bool:
        return self.kind in ("tool", "mcp")


def try_parse(text: object) -> Ref | None:
    try:
        return Ref.parse(text)  # type: ignore[arg-type]
    except RefError:
        return None
