# Live model runs

Every test and conformance scenario runs with scripted models, so CI needs no API key. The **Live model run** workflow checks the same code against a real model.

## What it does

It runs the [docs-qa](../examples/docs-qa/) eval suite (five questions, retrieval, citations and an LLM judge) on each build target you choose, with an OpenAI model you name, and uploads the JSON, JUnit and Markdown results as artifacts. A run costs a few cents with a small model.

## Setting it up

1. In the repository's **Settings → Secrets and variables → Actions**, add a repository secret named `OPENAI_API_KEY`.
2. Open **Actions → Live model run → Run workflow**, enter a model id (used for both the agent and the judge) and, if you like, fewer targets.

Without the secret, each job stops with a notice and passes, so the workflow is safe to run from a fork.

## Running it locally

```bash
uv sync --extra openai-agents
export OPENAI_API_KEY=...            # never commit it
export DEFAULT_MODEL=<model id> JUDGE_MODEL=<model id>
uv run uaps evaluate --project examples/docs-qa --target openai-agents
```

For LangGraph also install `langchain-openai`, and for Google ADK with an OpenAI model install `litellm`.

The eval gate (pass rates and the per-case cost budget, with illustrative prices in `x-pricing`) can fail with a real model even when everything works; read the Markdown report to see which metric missed.
