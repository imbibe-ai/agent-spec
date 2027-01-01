"""Resolve model profiles, environment variables and secrets at run time."""
from __future__ import annotations

import os
import re
from typing import Any, Mapping

from ..loader import ProjectBundle
from ..models import ModelConfig
from ..refs import try_parse

_VAR = re.compile(r"\$\{([A-Z_][A-Z0-9_]*)\}")


class ConfigError(Exception):
    pass


def environment_variables(bundle: ProjectBundle, environment: str | None) -> dict[str, str]:
    env = bundle.project.spec.environments.get(environment or "") if environment else None
    out = dict(env.variables) if env else {}
    return out


def substitute(text: str, variables: Mapping[str, str], environ: Mapping[str, str] | None = None) -> str:
    environ = os.environ if environ is None else environ

    def repl(m: re.Match[str]) -> str:
        name = m.group(1)
        if name in environ:
            return environ[name]
        if name in variables:
            return variables[name]
        raise ConfigError(f"${{{name}}} is not set: define it in the environment's variables or export it")

    return _VAR.sub(repl, text)


def secret(ref: str | None, environ: Mapping[str, str] | None = None) -> str | None:
    """The value of ``secret:NAME`` from the process environment."""
    if not ref:
        return None
    environ = os.environ if environ is None else environ
    name = ref.split(":", 1)[1]
    return environ.get(name)


def resolve_model(bundle: ProjectBundle, model: str | ModelConfig, environment: str | None = None) -> ModelConfig:
    """A concrete model profile: alias looked up (with per-environment override) and ${VAR}s filled in."""
    if isinstance(model, str):
        r = try_parse(model)
        if r is None or r.kind != "model":
            raise ConfigError(f"{model!r} is not a model reference")
        env = bundle.project.spec.environments.get(environment or "") if environment else None
        cfg = (env.models.get(r.name) if env else None) or bundle.project.spec.models.get(r.name)
        if cfg is None:
            raise ConfigError(f"model alias {r.name!r} is not declared")
    else:
        cfg = model
    variables = environment_variables(bundle, environment)
    data: dict[str, Any] = cfg.model_dump()
    data["model"] = substitute(cfg.model, variables)
    if cfg.endpoint:
        data["endpoint"] = substitute(cfg.endpoint, variables)
    return ModelConfig.model_validate(data)


def litellm_name(cfg: ModelConfig) -> str:
    """``provider/model`` as LiteLLM spells it."""
    return cfg.model if "/" in cfg.model and cfg.provider in ("litellm",) else f"{cfg.provider}/{cfg.model}"
