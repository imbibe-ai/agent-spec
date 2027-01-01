# Evaluation

Stage 7 of the lifecycle. An `EvalSuite` says what to evaluate and how good is good enough; `agent-spec evaluate` runs it on a build target and writes results.

```bash
agent-spec evaluate                                   # every suite, on the manifest's first target, real models
agent-spec evaluate research-quality -t langgraph     # one suite, one target
agent-spec evaluate --fixtures evals/research-quality/fixtures.py   # offline: scripted model, no keys, no network
agent-spec evaluate --format markdown                 # print a summary for a pull request
```

Exit code 1 means a suite with `gate: true` failed.

## What a run does

1. Loads the dataset (JSONL, CSV or YAML). Each case has an `input` and optional `id`, `expected` and `context` (field names are configurable under `dataset.fields`).
2. Runs the target (`agent:`, `workflow:` or `tool:`) once per case and repetition on the chosen build target, recording output, errors, latency, tool calls and token usage.
3. Scores every run with every metric. A run that errored scores 0 on every metric.
4. Applies thresholds, budgets and the regression baseline, and writes `.agentspec/results/<suite>.json` plus JUnit XML and Markdown when `report.formats` asks for them.

## Metrics

Built-in metrics are listed in [SPECIFICATION.md §7](../SPECIFICATION.md#7-evaluation). `builtin/llm-judge` runs a judge agent on the same build target with the metric's `judge` model and `params.rubric`; it scores 0–1, and a run passes when the score reaches `params.passScore` (default: `threshold.min`, else 0.5). In a fixtures file, script the judge as the agent `eval-judge-<metric name>`.

Other runners (`ragas/…`, `deepeval/…`, `promptfoo/…`, `inspect/…`, `openai-evals/…`) are plugins registered under the `agent_spec.runners` entry-point group. A metric whose runner is not installed is reported as **skipped**, never as passed; the validator warns about it (AS404).

## Thresholds, repetitions, budgets and regressions

- `threshold.min` / `max` apply to the mean score; `passRate` to the share of cases that passed.
- With `repetitions: k`, a case passes only if all k runs pass (pass^k), which catches flaky agents.
- `budgets` fail the suite when p95 latency or the mean tokens or cost per case go over. Cost comes from an optional `x-pricing: {inputPerMTok, outputPerMTok}` on the model profile (USD per million tokens); Agent Spec ships no price list.
- `regression.baseline` is a results file (relative to the suite folder) or a git ref whose `.agentspec/results/<suite>.json` to compare with. A metric whose mean drops by more than `maxDrop` fails. `--baseline FILE` overrides it.

## Fixtures for offline runs

A fixtures file is plain Python that may define:

| Name | Purpose |
|---|---|
| `script()` or `SCRIPT` | a `Script` of per-agent policies that replaces the LLM |
| `TOOL_OVERRIDES` | `{tool ref: function}` replacing tools (for example MCP tools) |
| `approvals()` or `APPROVALS` | a `ScriptedApprovals` answering human steps and tool approvals |

With fixtures and no `--target`, the scripted reference target is used. With `--target langgraph` (or any other), the same script runs inside the real framework, which is how the conformance suite compares targets.

## Reporting to OpenTelemetry

Every results file has an `otel` list: one record per metric and case with `gen_ai.evaluation.name`, `gen_ai.evaluation.score.value`, `gen_ai.evaluation.score.label` and `gen_ai.evaluation.explanation`, the OpenTelemetry GenAI attribute names, ready to attach to spans or export.
