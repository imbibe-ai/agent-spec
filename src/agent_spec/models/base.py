"""Pydantic base classes shared by every Agent Spec model.

Field names are snake_case in Python and camelCase in YAML (``side_effects`` ↔
``sideEffects``). Keys that start with ``x-`` are target-specific extensions:
they are collected into ``extensions`` and written back unchanged.

The JSON Schemas are the normative definition. These models are hand-written,
kept in step by ``tests/test_models.py``, and add typed access; they do not
re-implement every schema rule.
"""
from __future__ import annotations

from typing import Any, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel


class SpecModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
        validate_default=False,
    )

    extensions: dict[str, Any] = Field(default_factory=dict, exclude=True, repr=False)

    @model_validator(mode="before")
    @classmethod
    def _collect_extensions(cls, data: Any) -> Any:
        if isinstance(data, dict):
            ext = {k: v for k, v in data.items() if isinstance(k, str) and k.startswith("x-")}
            if ext:
                data = {k: v for k, v in data.items() if k not in ext}
                data["extensions"] = {**data.get("extensions", {}), **ext}
        return data

    def to_doc(self) -> dict[str, Any]:
        """Serialize back to the YAML/JSON document shape (camelCase, x- keys restored)."""
        return _restore(self)

    def extension(self, target: str) -> dict[str, Any]:
        """Settings under ``x-<target>``, or an empty dict."""
        value = self.extensions.get(f"x-{target}", {})
        return value if isinstance(value, dict) else {}


def _restore(value: Any) -> Any:
    if isinstance(value, SpecModel):
        out: dict[str, Any] = {}
        for name, field in type(value).model_fields.items():
            if name == "extensions":
                continue
            v = getattr(value, name)
            if v is None:
                continue
            if name not in value.model_fields_set:
                continue  # keep documents minimal: only what the author wrote
            out[field.alias or name] = _restore(v)
        out.update(value.extensions)
        return out
    if isinstance(value, list):
        return [_restore(v) for v in value]
    if isinstance(value, dict):
        return {k: _restore(v) for k, v in value.items()}
    if isinstance(value, BaseModel):
        return value.model_dump(by_alias=True, exclude_none=True)
    return value


class Metadata(SpecModel):
    name: str
    version: str | None = None
    description: str | None = None
    labels: dict[str, str] = Field(default_factory=dict)
    annotations: dict[str, str] = Field(default_factory=dict)


class Document(SpecModel):
    """The envelope every Agent Spec file shares."""

    api_version: str
    kind: str
    metadata: Metadata

    @property
    def name(self) -> str:
        return self.metadata.name


class ModelConfig(SpecModel):
    provider: str
    model: str
    endpoint: str | None = None
    api_key: str | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)


JsonSchema = dict[str, Any]
Number = Union[int, float]
