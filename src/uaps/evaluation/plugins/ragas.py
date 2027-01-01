"""``ragas/<metric>``: RAGAS metrics (needs ``ragas`` 0.4 or later: ``uv add 'uaps[ragas]'``).

Each case becomes one RAGAS sample:

- ``user_input``: the case input's question (``params.question`` is a path into the input);
- ``response``: the target's output (``params.path`` is a path into it);
- ``retrieved_contexts``: results of the tools in ``params.contextsFrom`` (e.g. ``[tool:search-docs]``), else the case's ``context``;
- ``reference``: the case's ``expected`` (``params.reference`` is a path into it).

Metrics that need a model use the metric's ``judge`` profile (OpenAI and other
OpenAI-compatible providers); ``params.embeddingModel`` names the embedding
model for the metrics that need one. A case passes when its score is at least
``params.passScore`` (default 0.7).
"""
from __future__ import annotations

import inspect
from typing import Any

from ...models import Metric
from ..metrics import CaseRun, MetricContext, MetricFn, MetricSkipped, Score
from . import case_contexts, case_question, case_reference, case_response

#: metric name in an eval suite -> ragas.metrics.collections class name
METRICS = {
    "faithfulness": "Faithfulness",
    "answer-relevancy": "AnswerRelevancy",
    "answer-correctness": "AnswerCorrectness",
    "answer-accuracy": "AnswerAccuracy",
    "context-precision": "ContextPrecision",
    "context-recall": "ContextRecall",
    "context-relevance": "ContextRelevance",
    "context-utilization": "ContextUtilization",
    "factual-correctness": "FactualCorrectness",
    "response-groundedness": "ResponseGroundedness",
    "noise-sensitivity": "NoiseSensitivity",
    "semantic-similarity": "SemanticSimilarity",
    "string-similarity": "NonLLMStringSimilarity",
    "string-presence": "StringPresence",
    "exact-match": "ExactMatch",
    "bleu": "BleuScore",
    "rouge": "RougeScore",
    "chrf": "CHRFScore",
}


class RagasRunner:
    name = "ragas"

    def __init__(self) -> None:
        self._bundle: Any = None

    def metrics(self) -> dict[str, MetricFn]:
        try:
            import ragas.metrics.collections  # noqa: F401
        except ImportError:  # not installed: the runner reports ragas metrics as skipped
            return {}
        return {name: self._metric(cls) for name, cls in METRICS.items()}

    def _metric(self, class_name: str) -> MetricFn:
        async def score(m: Metric, run: CaseRun, ctx: MetricContext) -> Score:
            from ragas.metrics import collections
            cls = getattr(collections, class_name)
            if _needs_model(cls) and getattr(getattr(ctx, "evaluator", None), "script", None) is not None:
                raise MetricSkipped(f"ragas/{m.metric_name} needs a real model; skipped in offline (scripted) runs")
            try:
                metric = cls(**_init_args(cls, m, ctx))
            except _NeedsModel as e:
                return Score(0.0, False, str(e), label="error")
            values = {
                "user_input": case_question(run, m.params.get("question")),
                "response": case_response(run, m.params.get("path")),
                "retrieved_contexts": case_contexts(run, m.params.get("contextsFrom")),
                "reference": case_reference(run, m.params.get("reference")),
                "reference_contexts": list(m.params.get("referenceContexts") or []),
            }
            sig = inspect.signature(metric.ascore)
            args = {k: v for k, v in values.items() if k in sig.parameters}
            missing = [k for k, p in sig.parameters.items() if k != "self" and p.default is p.empty and args.get(k) in (None, [], "")]
            if missing:
                return Score(0.0, False, f"ragas {class_name} needs {', '.join(missing)} for this case", label="error")
            try:
                result = await metric.ascore(**args)
            except ImportError as e:  # some metrics need optional packages of their own
                return Score(0.0, False, f"ragas {class_name}: {e}", label="error")
            value = float(getattr(result, "value", result) or 0.0)
            threshold = float(m.params.get("passScore", 0.7))
            reason = getattr(result, "reason", None) or ""
            return Score(value, value >= threshold, str(reason)[:500])

        return score


class _NeedsModel(Exception):
    pass


def _needs_model(cls: Any) -> bool:
    params = inspect.signature(cls.__init__).parameters
    return any(n in params and params[n].default is inspect.Parameter.empty for n in ("llm", "embeddings"))


def _init_args(cls: Any, m: Metric, ctx: MetricContext) -> dict[str, Any]:
    params = inspect.signature(cls.__init__).parameters
    args: dict[str, Any] = {}
    if "llm" in params and params["llm"].default is inspect.Parameter.empty or "llm" in params and m.judge:
        args["llm"] = _llm(m, ctx)
    if "embeddings" in params and (params["embeddings"].default is inspect.Parameter.empty or m.params.get("embeddingModel")):
        args["embeddings"] = _embeddings(m, ctx)
    return args


def _judge_config(m: Metric, ctx: MetricContext) -> Any:
    if m.judge is None:
        raise _NeedsModel(f"ragas metric {m.metric} needs a model: set judge on the metric")
    evaluator = getattr(ctx, "evaluator", None)
    bundle = getattr(evaluator, "bundle", None)
    environment = getattr(evaluator, "environment", None)
    from ...runtime.env import resolve_model

    return resolve_model(bundle, m.judge, environment)


def _client(cfg: Any) -> Any:
    from openai import AsyncOpenAI

    from ...runtime.env import secret

    return AsyncOpenAI(api_key=secret(cfg.api_key), base_url=cfg.endpoint)


def _llm(m: Metric, ctx: MetricContext) -> Any:
    from ragas.llms import llm_factory

    cfg = _judge_config(m, ctx)
    provider = "openai" if cfg.provider in ("openai", "azure-openai", "litellm", "ollama") else cfg.provider
    return llm_factory(cfg.model, provider=provider, client=_client(cfg))


def _embeddings(m: Metric, ctx: MetricContext) -> Any:
    from ragas.embeddings import embedding_factory

    cfg = _judge_config(m, ctx)
    model = m.params.get("embeddingModel")
    if not model:
        raise _NeedsModel(f"ragas metric {m.metric} needs params.embeddingModel")
    return embedding_factory("openai", model=model, client=_client(cfg))
