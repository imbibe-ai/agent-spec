"""``uaps deploy render``: Docker Compose and Kubernetes files for a Deployment (SPECIFICATION.md §8.4).

The files run the target's build folder with ``uaps serve``. Variables are written
as values; secrets are only named: Compose passes them through from the shell that
runs ``docker compose up``, and Kubernetes reads them from a Secret you create.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .loader import Loaded, ProjectBundle
from .models import Deployment


@dataclass
class Rendered:
    deployment: str
    out_dir: Path
    build_dir: Path
    files: list[Path] = field(default_factory=list)
    secrets: list[str] = field(default_factory=list)


def _k8s_name(s: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in s.lower()).strip("-")[:63]


def _secret(ref: str) -> str:
    return ref.split(":", 1)[1] if ref.startswith("secret:") else ref


def secret_names(bundle: ProjectBundle, d: Deployment) -> list[str]:
    env = bundle.project.spec.environments.get(d.spec.environment or "") if bundle.manifest else None
    names = [_secret(s) for s in (env.secrets if env else [])]
    for m in bundle.project.spec.models.values() if bundle.manifest else []:
        key = getattr(m, "api_key", None)
        if key:
            names.append(_secret(key))
    return sorted(set(names))


def _variables(bundle: ProjectBundle, d: Deployment) -> dict[str, str]:
    env = bundle.project.spec.environments.get(d.spec.environment or "") if bundle.manifest else None
    out = dict(env.variables) if env else {}
    out.update(d.spec.variables)
    if d.spec.public_url:
        out["UAPS_PUBLIC_URL"] = d.spec.public_url
    return out


def _command(d: Deployment) -> list[str]:
    cmd = ["serve", "--host", "0.0.0.0", "--port", str(d.spec.port)]
    if d.spec.approvals == "approve-all":
        cmd.append("--yes")
    return cmd


def image_for(bundle: ProjectBundle, d: Deployment) -> str:
    return d.spec.image or f"{_k8s_name(bundle.name)}-{d.spec.target}:{bundle.project.metadata.version or 'latest'}"


def compose(bundle: ProjectBundle, ld: Loaded[Deployment], build_rel: str) -> dict[str, Any]:
    d = ld.doc
    env: dict[str, Any] = dict(_variables(bundle, d))
    for s in secret_names(bundle, d):
        env[s] = None  # passed through from the shell; never written
    svc: dict[str, Any] = {
        "image": image_for(bundle, d),
        "build": {"context": build_rel},
        "command": _command(d),
        "ports": [f"{d.spec.port}:{d.spec.port}"],
        "environment": env,
        "healthcheck": {"test": ["CMD", "python", "-c",
                                 f"import urllib.request; urllib.request.urlopen('http://127.0.0.1:{d.spec.port}/healthz')"],
                        "interval": "30s", "timeout": "5s", "retries": 3},
        "restart": "unless-stopped",
    }
    if d.spec.replicas > 1:
        svc["deploy"] = {"replicas": d.spec.replicas}
        svc["ports"] = [str(d.spec.port)]
    return {"services": {_k8s_name(ld.name): svc}}


def kubernetes(bundle: ProjectBundle, ld: Loaded[Deployment]) -> list[dict[str, Any]]:
    d = ld.doc
    name = _k8s_name(ld.name)
    labels = {"app.kubernetes.io/name": name, "app.kubernetes.io/part-of": _k8s_name(bundle.name),
              "app.kubernetes.io/managed-by": "uaps"}
    meta: dict[str, Any] = {"name": name, "labels": labels}
    if d.spec.kubernetes.namespace:
        meta["namespace"] = d.spec.kubernetes.namespace
    secret = d.spec.kubernetes.secret_name or f"{name}-secrets"
    env: list[dict[str, Any]] = [{"name": k, "value": v} for k, v in sorted(_variables(bundle, d).items())]
    env += [{"name": s, "valueFrom": {"secretKeyRef": {"name": secret, "key": s}}} for s in secret_names(bundle, d)]
    container: dict[str, Any] = {
        "name": name,
        "image": image_for(bundle, d),
        "args": _command(d),
        "ports": [{"name": "http", "containerPort": d.spec.port}],
        "env": env,
        "readinessProbe": {"httpGet": {"path": "/healthz", "port": "http"}, "periodSeconds": 10},
        "livenessProbe": {"httpGet": {"path": "/healthz", "port": "http"}, "periodSeconds": 30},
        "securityContext": {"allowPrivilegeEscalation": False, "runAsNonRoot": True, "runAsUser": 10001},
    }
    req = {k: v for k, v in (("cpu", d.spec.resources.cpu), ("memory", d.spec.resources.memory)) if v}
    if req:
        container["resources"] = {"requests": req}
    deployment = {
        "apiVersion": "apps/v1", "kind": "Deployment", "metadata": meta,
        "spec": {"replicas": d.spec.replicas, "selector": {"matchLabels": {"app.kubernetes.io/name": name}},
                 "template": {"metadata": {"labels": labels}, "spec": {"containers": [container]}}},
    }
    service = {
        "apiVersion": "v1", "kind": "Service", "metadata": meta,
        "spec": {"type": d.spec.kubernetes.service_type, "selector": {"app.kubernetes.io/name": name},
                 "ports": [{"name": "http", "port": 80, "targetPort": "http"}]},
    }
    return [deployment, service]


def render(bundle: ProjectBundle, name: str, out_dir: Path | None = None, *, build: bool = True) -> Rendered:
    """Write the deployment's files (and the target build they run) and return what was written."""
    from .adapters import get_adapter

    ld = bundle.deployments.get(name)
    if ld is None:
        raise KeyError(f"deployment {name!r} not found under {bundle.project.spec.paths.deployment}/")
    d = ld.doc
    root_build = bundle.root / bundle.project.spec.paths.build
    out = out_dir or root_build / "deploy" / name
    out.mkdir(parents=True, exist_ok=True)
    build_dir = root_build / d.spec.target
    if build:
        get_adapter(d.spec.target).build(bundle, build_dir)
    res = Rendered(name, out, build_dir, secrets=secret_names(bundle, d))
    header = f"# Generated by uaps from {ld.path.relative_to(bundle.root)}. Re-render with `uaps deploy render {name}`.\n"
    if "docker-compose" in d.spec.platforms:
        import os

        rel = os.path.relpath(build_dir, out)
        p = out / "docker-compose.yaml"
        p.write_text(header + "# Secrets are read from your shell: export them before `docker compose up`.\n"
                     + yaml.safe_dump(compose(bundle, ld, rel), sort_keys=False), encoding="utf-8")
        res.files.append(p)
    if "kubernetes" in d.spec.platforms:
        secret = d.spec.kubernetes.secret_name or f"{_k8s_name(name)}-secrets"
        note = ""
        if res.secrets:
            ns = f" -n {d.spec.kubernetes.namespace}" if d.spec.kubernetes.namespace else ""
            note = (f"# Create the secret first:\n#   kubectl create secret generic {secret}{ns} "
                    + " ".join(f"--from-literal={s}=..." for s in res.secrets) + "\n")
        p = out / "kubernetes.yaml"
        p.write_text(header + note + yaml.safe_dump_all(kubernetes(bundle, ld), sort_keys=False), encoding="utf-8")
        res.files.append(p)
    return res
