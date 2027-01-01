"""Build targets. Built-in adapters plus any registered under the ``uaps.adapters`` entry-point group."""
from __future__ import annotations

from functools import lru_cache
from importlib import import_module
from importlib.metadata import entry_points

from .base import FEATURES, Adapter, BuildError, BuildResult, Support

BUILTIN = {
    "langgraph": "uaps.adapters.langgraph:LangGraphAdapter",
    "openai-agents": "uaps.adapters.openai_agents:OpenAIAgentsAdapter",
    "crewai": "uaps.adapters.crewai:CrewAIAdapter",
    "google-adk": "uaps.adapters.google_adk:GoogleADKAdapter",
    "reference": "uaps.adapters.reference:ReferenceAdapter",
}


class UnknownTarget(KeyError):
    pass


def _load(path: str) -> type[Adapter]:
    mod, _, cls = path.partition(":")
    return getattr(import_module(mod), cls)


@lru_cache(maxsize=None)
def registry() -> dict[str, str]:
    out = dict(BUILTIN)
    for ep in entry_points(group="uaps.adapters"):
        out.setdefault(ep.name, ep.value)
    return out


def get_adapter(name: str) -> Adapter:
    path = registry().get(name)
    if path is None:
        raise UnknownTarget(f"unknown target {name!r}; known targets: {', '.join(sorted(registry()))}")
    return _load(path)()


def all_adapters(include_reference: bool = False) -> list[Adapter]:
    return [get_adapter(n) for n in registry() if include_reference or n != "reference"]


__all__ = ["UnknownTarget", "Adapter", "BuildError", "BuildResult", "FEATURES", "Support", "all_adapters", "get_adapter", "registry"]
