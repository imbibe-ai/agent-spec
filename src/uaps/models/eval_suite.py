from __future__ import annotations

from typing import Any, Literal, Union

from pydantic import Field

from .base import Number, Document, ModelConfig, SpecModel

Runner = Literal["builtin", "promptfoo", "ragas", "deepeval", "inspect", "openai-evals"]
Category = Literal["correctness", "grounding", "hallucination", "safety", "robustness", "latency", "cost", "tool-use"]


class DatasetFields(SpecModel):
    input: str = "input"
    expected: str = "expected"
    context: str = "context"
    id: str = "id"


class Dataset(SpecModel):
    path: str
    format: Literal["jsonl", "csv", "yaml"] = "jsonl"
    fields: DatasetFields = Field(default_factory=DatasetFields)


class Threshold(SpecModel):
    min: Number | None = None
    max: Number | None = None
    pass_rate: Number | None = None


class Metric(SpecModel):
    name: str
    category: Category
    metric: str
    params: dict[str, Any] = Field(default_factory=dict)
    judge: Union[str, ModelConfig, None] = None
    threshold: Threshold | None = None

    @property
    def runner(self) -> str:
        return self.metric.split("/", 1)[0]

    @property
    def metric_name(self) -> str:
        return self.metric.split("/", 1)[1]


class Budgets(SpecModel):
    latency_ms_p95: Number | None = None
    input_tokens_per_case: Number | None = None
    output_tokens_per_case: Number | None = None
    cost_usd_per_case: Number | None = None


class Regression(SpecModel):
    baseline: str | None = None
    max_drop: Number | None = None


class Report(SpecModel):
    formats: list[Literal["json", "junit", "markdown"]] = Field(default_factory=lambda: ["json"])
    otel: bool = False


class EvalSuiteSpecBody(SpecModel):
    target: str
    covers: list[str] = Field(default_factory=list)
    runner: Runner = "builtin"
    dataset: Dataset
    repetitions: int = 1
    metrics: list[Metric]
    budgets: Budgets | None = None
    regression: Regression | None = None
    gate: bool = True
    report: Report = Field(default_factory=Report)


class EvalSuite(Document):
    kind: Literal["EvalSuite"] = "EvalSuite"
    spec: EvalSuiteSpecBody
