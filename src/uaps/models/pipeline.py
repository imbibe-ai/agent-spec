"""The Pipeline kind: a retrieval (RAG) pipeline that agents query through spec.knowledge."""
from __future__ import annotations

from typing import Literal

from pydantic import Field

from .base import Document, SpecModel


class PipelineSource(SpecModel):
    path: str
    format: Literal["text", "markdown", "jsonl"] | None = None
    text_field: str = "text"


class Chunking(SpecModel):
    strategy: Literal["paragraph", "fixed"] = "paragraph"
    size: int = 800
    overlap: int = 0


class PipelineIndex(SpecModel):
    type: Literal["bm25", "embedding"] = "bm25"
    model: str | None = None


class Retrieval(SpecModel):
    k: int = 4
    min_score: float | None = None


class PipelineSpecBody(SpecModel):
    description: str | None = None
    sources: list[PipelineSource]
    chunking: Chunking = Field(default_factory=Chunking)
    index: PipelineIndex = Field(default_factory=PipelineIndex)
    retrieval: Retrieval = Field(default_factory=Retrieval)


class Pipeline(Document):
    kind: Literal["Pipeline"] = "Pipeline"
    spec: PipelineSpecBody


__all__ = ["Pipeline", "PipelineSpecBody", "PipelineSource", "Chunking", "PipelineIndex", "Retrieval"]
