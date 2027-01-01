"""Diagnostics: every problem the loader or validator finds.

Codes are stable and documented in SPECIFICATION.md (section "Validation
rules"). Tools and CI can filter on them.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Iterable


class Severity(str, Enum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


@dataclass(frozen=True)
class Diagnostic:
    code: str
    severity: Severity
    message: str
    file: Path | None = None
    location: str = ""  # JSON-pointer-like path inside the document, e.g. spec/steps/1/needs

    def format(self, root: Path | None = None) -> str:
        where = ""
        if self.file is not None:
            f = self.file
            if root is not None:
                try:
                    f = self.file.resolve().relative_to(root.resolve())
                except ValueError:
                    pass
            where = str(f)
            if self.location:
                where += f" [{self.location}]"
            where += ": "
        return f"{where}{self.severity.value} {self.code}: {self.message}"

    def to_dict(self, root: Path | None = None) -> dict:
        f = None
        if self.file is not None:
            f = str(self.file)
            if root is not None:
                try:
                    f = str(self.file.resolve().relative_to(root.resolve()))
                except ValueError:
                    pass
        return {"code": self.code, "severity": self.severity.value, "message": self.message, "file": f, "location": self.location}


@dataclass
class DiagnosticList:
    items: list[Diagnostic] = field(default_factory=list)

    def add(self, code: str, severity: Severity, message: str, file: Path | None = None, location: str = "") -> None:
        self.items.append(Diagnostic(code, severity, message, file, location))

    def error(self, code: str, message: str, file: Path | None = None, location: str = "") -> None:
        self.add(code, Severity.ERROR, message, file, location)

    def warning(self, code: str, message: str, file: Path | None = None, location: str = "") -> None:
        self.add(code, Severity.WARNING, message, file, location)

    def info(self, code: str, message: str, file: Path | None = None, location: str = "") -> None:
        self.add(code, Severity.INFO, message, file, location)

    def extend(self, other: Iterable[Diagnostic]) -> None:
        self.items.extend(other)

    @property
    def errors(self) -> list[Diagnostic]:
        return [d for d in self.items if d.severity is Severity.ERROR]

    @property
    def warnings(self) -> list[Diagnostic]:
        return [d for d in self.items if d.severity is Severity.WARNING]

    def __iter__(self):
        return iter(self.items)

    def __len__(self) -> int:
        return len(self.items)

    def codes(self) -> list[str]:
        return [d.code for d in self.items]


#: Human-readable titles for every code, used by docs and ``uaps explain``.
CODES: dict[str, str] = {
    # Loading and structure
    "AS001": "File could not be read or parsed",
    "AS002": "Unknown or missing kind",
    "AS003": "Unsupported apiVersion",
    "AS010": "Project manifest (agent-project.yaml) not found",
    "AS011": "Duplicate component name",
    "AS012": "More than one Project document",
    "AS100": "Document does not match its JSON Schema",
    "AS101": "metadata.name does not match the file or folder name",
    "AS102": "SKILL.md has no valid YAML frontmatter",
    "AS103": "Skill name does not match its folder",
    "AS104": "UAPS document outside the discovery paths",
    "AS105": "Embedded input/output schema is not a valid JSON Schema",
    # References
    "AS201": "Model alias not declared in the manifest",
    "AS202": "Native tool not found",
    "AS203": "MCP server not declared in the manifest",
    "AS204": "MCP tool not listed in the server's allowTools",
    "AS205": "Skill not found",
    "AS206": "Agent not found",
    "AS207": "Workflow not found",
    "AS208": "Prompt not found or version mismatch",
    "AS209": "Pipeline not found",
    "AS210": "Instructions file not found",
    "AS211": "Tool implementation file not found",
    "AS212": "Eval dataset file not found",
    "AS213": "Entrypoint does not resolve",
    "AS214": "Agent hands off to itself",
    "AS215": "Reference kind not allowed or not supported here",
    # Permissions and approvals
    "AS220": "Approval override is looser than the tool's own rule",
    "AS221": "MCP tool has no declared side-effect class; treated as external",
    "AS222": "toolPolicies names a tool that allowTools does not list",
    "AS223": "HTTP tool's host is not in the agent's permissions.network.allow",
    "AS224": "Policy not found",
    "AS225": "A policy forbids binding this tool",
    "AS226": "Pipeline source matches no files",
    "AS227": "Embedding index has no model",
    "AS228": "Deployment environment is not defined in the manifest",
    "AS229": "Deployment approves every request",
    # Workflows
    "AS300": "Duplicate step id",
    "AS301": "Step needs an unknown step",
    "AS302": "Step dependencies form a cycle",
    "AS303": "Expression syntax error",
    "AS304": "Expression references an unknown or non-upstream step",
    "AS305": "Unknown state key",
    "AS306": "Workflow input field not declared",
    "AS307": "Step input key not declared by its target",
    "AS308": "Required input of the step's target is not provided",
    "AS309": "Literal step input does not match the target's input schema",
    "AS310": "Workflow calls itself",
    "AS311": "State key is read before any upstream step writes it",
    "AS312": "Unknown expression root or function",
    # Evaluations
    "AS401": "Unknown built-in metric",
    "AS402": "Judge metric has no judge model",
    "AS403": "Requirement id not found in specs",
    "AS404": "Metric needs a runner other than the suite's",
    "AS405": "Dataset line is not valid",
    "AS406": "Duplicate dataset case id",
    # Security and environment
    "AS500": "Value looks like an inline secret",
    "AS501": "Environment variable is not defined in any environment",
    "AS502": "Secret is not listed by any environment",
    # Skills
    "AS600": "Skill requires a tool the agent does not bind",
    # Build targets
    "AS700": "The build target does not support a feature the project uses",
    "AS701": "The build target emulates a feature the project uses",
    "AS702": "The build target cannot enforce a declared permission",
    "AS703": "The build target is not listed in the manifest's targets",
}
