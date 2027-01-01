"""The Deployment kind: how a build runs as a service (``uaps deploy render``)."""
from __future__ import annotations

from typing import Literal

from pydantic import Field

from .base import Document, SpecModel

Platform = Literal["docker-compose", "kubernetes"]


class Resources(SpecModel):
    cpu: str | None = None
    memory: str | None = None


class KubernetesOptions(SpecModel):
    namespace: str | None = None
    secret_name: str | None = None
    service_type: Literal["ClusterIP", "NodePort", "LoadBalancer"] = "ClusterIP"


class DeploymentSpecBody(SpecModel):
    target: Literal["langgraph", "openai-agents", "crewai", "google-adk", "reference"]
    environment: str | None = None
    platforms: list[Platform] = Field(default_factory=lambda: ["docker-compose", "kubernetes"])
    image: str | None = None
    port: int = 8080
    public_url: str | None = None
    replicas: int = 1
    approvals: Literal["deny", "approve-all"] = "deny"
    variables: dict[str, str] = Field(default_factory=dict)
    resources: Resources = Field(default_factory=Resources)
    kubernetes: KubernetesOptions = Field(default_factory=KubernetesOptions)


class Deployment(Document):
    kind: Literal["Deployment"] = "Deployment"
    spec: DeploymentSpecBody


__all__ = ["Deployment", "DeploymentSpecBody", "Resources", "KubernetesOptions"]
