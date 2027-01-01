"""Universal Agent Project Spec (UAPS): a universal specification for agentic AI development.

An open-source initiative by Imbibe AI.

Quick start::

    import uaps

    report = uaps.validate("examples/research-assistant")
    for d in report.diagnostics:
        print(d.format(report.bundle.root))

    bundle = uaps.load_project("examples/research-assistant")
    researcher = bundle.agents["researcher"].doc
    print(researcher.spec.role)
"""
from ._version import API_VERSION, __version__
from .diagnostics import CODES, Diagnostic, DiagnosticList, Severity
from .loader import Loaded, ProjectBundle, ProjectLoadError, load_project
from .refs import Ref, RefError
from .validator import ValidationReport, validate

__all__ = [
    "API_VERSION", "CODES", "Diagnostic", "DiagnosticList", "Loaded", "ProjectBundle", "ProjectLoadError",
    "Ref", "RefError", "Severity", "ValidationReport", "__version__", "load_project", "validate",
]
