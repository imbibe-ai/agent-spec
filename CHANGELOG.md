# Changelog

All notable changes to this project are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/). Specification changes are marked **spec**.

## [Unreleased]

### Changed
- The project is now **Universal Agent Project Spec (UAPS)**, formerly Agent Spec. The Python package, distribution and CLI are `uaps` (was `agent_spec` / `agent-spec`), the adapter and runner entry-point groups are `uaps.adapters` and `uaps.runners`, and results go to `.uaps/results/`.
- **spec** `apiVersion` is now `uaps.imbibe.ai/v1alpha1` (was `agentspec.imbibe.ai/v1alpha1`), schema `$id`s moved to `https://uaps.imbibe.ai/schemas/v1alpha1/`, the manifest's tooling range is `spec.uaps` (was `spec.agentspec`), the skill metadata hint is `uaps.requires-tools`, and evaluation records use `uaps.eval.*` attributes. Nothing was released under the old names, so there is no compatibility shim. Diagnostic codes keep their `AS` prefix.

### Added
- **v0.3.** **spec** The `Pipeline` kind (`pipelines/<name>.yaml`, `pipeline:` references): sources, chunking, a BM25 or embedding index and retrieval settings. Agents that list a pipeline in `knowledge` get a `search_<name>` tool on every target, and `memory.longTerm.store` can rank recall with it (SPECIFICATION.md §8.2). AS209 is now "Pipeline not found"; new codes AS226 and AS227. docs/knowledge.md.
- **v0.3.** A2A 1.0: Agent Cards for agents with `a2a.expose` (`uaps a2a card`, and `agent-cards/` in every build), `uaps serve` (`/healthz`, `/run`, Agent Cards, and JSON-RPC `SendMessage` plus A2A 0.3 `message/send` at `/a2a/<agent>`), and an A2A client behind `a2a:` handoffs and `remote-agent` steps, which now work on every target. Two conformance scenarios (32 in all) check them. SPECIFICATION.md §8.3, docs/serving.md.
- **v0.3.** **spec** The `Deployment` kind (`deployment/<name>.yaml`) and `uaps deploy render`, which builds the target and writes Docker Compose and Kubernetes (Deployment and Service) files that run `uaps serve`, with secrets referenced by name only. New codes AS228 and AS229. Builds can serve (`python app.py serve`) and their Dockerfile runs as a non-root user.
- **v0.3.** Oracle Agent Spec: `uaps export oracle-agentspec` (and `uaps build --target oracle-agentspec`) writes Open Agent Specification JSON that loads in Oracle's `pyagentspec`, with a report of what Agent Spec cannot carry; `uaps import oracle-agentspec` reads Agents, Swarms and Flows back. Round-trip tests check that exported projects come back unchanged, and a CI job loads every export with `pyagentspec`. SPECIFICATION.md §8.5, docs/oracle-agentspec.md.
- **v0.2.** Native workflow graphs on Google ADK (an ADK 2 graph `Workflow`, one `FunctionNode` per step, `JoinNode`s for fan-in) and CrewAI (a `Flow` with `@start` and `@listen(and_(...))`), like LangGraph's `StateGraph`; the OpenAI Agents SDK still runs workflows in the UAPS runtime.
- **spec** The `Policy` kind (`policies/<name>.yaml`, `policy:` references): permissions, denied tools, a side-effect ceiling and guardrails, applied from the manifest (`spec.policies`) or per agent; rules combine strictest-wins (SPECIFICATION.md §5.4). New codes AS224 (policy not found) and AS225 (a policy forbids a binding). `uaps add-policy`. docs/policies.md.
- **spec** Long-term memory (`memory.longTerm`) on every target: `remember` and `recall` tools, `agent`/`user`/`session`/`global` scopes, `retentionDays`, and a file store under `.uaps/memory/` (SPECIFICATION.md §8.1). A conformance scenario checks it (30 in all).
- Runner plugins `promptfoo/<assertion>` (grades recorded outputs with promptfoo's assertions through its echo provider, one process per metric) and `ragas/<metric>` (RAGAS 0.4 metrics from the case, the output and retrieved tool results; `uaps[ragas]`). Plugins may score all cases at once with a `batch` function.
- A GitHub Spec Kit extension adding `speckit.uaps.validate`, `speckit.uaps.evaluate` and `speckit.uaps.release` (with an `after_implement` hook); `uaps speckit export`.
- MCP over streamable HTTP is tested end to end (bearer token, allowTools filtering, a missing token refused) on mcp 1.x and 2.x; the client uses `streamable_http_client` where the installed mcp has it.
- `permissions.limits.maxTokensPerRun` is enforced on every target: each model call's usage is recorded through the framework's own hook (OpenAI Agents SDK run hooks, a LangChain callback, ADK's after_model_callback) and the call that passes the limit stops the run with `LimitExceeded`. CrewAI reports usage per kickoff, so it fails the run at the end. Scripted models can report usage (`Script(..., usage=(in, out))`), and two new conformance scenarios (29 in all) check usage and the limit on every target.
- **spec** `permissions.network.allow` now refuses native HTTP tools whose host is not allowed (`NETWORK_DENIED`), and the validator warns about them (AS223). SPECIFICATION.md §5.3 defines limits and the allow list.
- A manual "Live model run" workflow runs the docs-qa eval suite against a real OpenAI model on every target; it needs the repository secret `OPENAI_API_KEY`. docs/live-runs.md.
- uv support: `uv.lock`, a `dev` dependency group so `uv sync` sets up development, a declared conflict between the `crewai` and `openai-agents` extras, a uv CI job, and uv as the first install option in the README, getting-started guide and CONTRIBUTING (pip still works).
- Examples (Phase 8): `docs-qa` (retrieval-augmented Q&A with a dependency-free BM25 retriever, citations, groundedness judge, cost budget) and `refund-approvals` (parallel steps, conditions, a manager's decision as a human input step, an external HTTP tool with `approval: always`, error policies), each with a spec, eval suite and offline fixtures; docs/getting-started.md and examples/README.md. Every example passes its evals on all four frameworks.
- Evaluation (Phase 7): `uaps evaluate` with the built-in metrics (exact-match, contains, regex, json-schema, llm-judge, tool-called), thresholds, pass^k repetitions, latency/token/cost budgets, regression baselines (file or git ref), JSON/JUnit/Markdown reports with OpenTelemetry `gen_ai.evaluation.*` records, runner plugins (`uaps.runners`), and fixtures files for offline runs. docs/evaluation.md.
- Conformance suite (Phase 7): 27 scenarios in `uaps.conformance` and `uaps conformance --target`. LangGraph, OpenAI Agents SDK, CrewAI and Google ADK pass 27/27 with a scripted model. docs/conformance.md.
- Token usage is recorded from every framework; **spec** optional `x-pricing` on model profiles turns it into cost.
- Build targets (Phase 6) for **LangGraph**, the **OpenAI Agents SDK**, **CrewAI** and **Google ADK**, as entry-point plugins with per-feature support tables, portability checks (AS700–AS703), `uaps build`, `run`, `targets`, `portability` and `validate --target`. Build folders include the project, `app.py`, `requirements.txt`, a Dockerfile and a build report. docs/portability.md and docs/adapters.md.
- `uaps.runtime`: the reference runtime (workflow steps, human steps, state, expressions, error policies), the portable tool layer (input validation, effective approvals, call limits, tracing), built-in guardrails (`builtin/pii-redaction`, `builtin/no-secrets`), an MCP client (stdio and streamable HTTP, mcp 1.x and 2.x), and scripted models that run every target offline.
- A scripted `reference` target used by tests and offline evaluation.
- `uaps` CLI (Phase 5, Typer): `init`, `add-agent`, `add-tool`, `add-skill`, `add-workflow`, `add-eval`, `new-spec`, `validate` (text or JSON, `--strict`), `status`, `explain`, `schema show|export`. Scaffolded projects validate with no warnings; edits keep comments (ruamel.yaml).
- Lifecycle templates for every stage (constitution, spec, clarify, plan, tasks, release) and `uaps.lifecycle.status()`; docs/lifecycle.md and docs/cli.md.
- Python SDK `uaps` (Phase 4): loader with discovery by `apiVersion` and `kind`, Pydantic v2 models for every kind, typed references, the `${{ }}` expression language, workflow graph helpers, effective-approval policy, and a validator with stable diagnostic codes `AS001`–`AS600`.
- `pyproject.toml` packaging (`uaps`, Python 3.11+, Apache-2.0); schemas ship inside the wheel.
- SPECIFICATION.md (v1alpha1), VISION.md, ARCHITECTURE.md, CONTRIBUTING.md, GOVERNANCE.md, SECURITY.md.
- **spec** `mcpServers[].toolPolicies`: side-effect class and approval rule per MCP tool. Undeclared MCP tools are treated as `external`.
- **spec** The workflow expression language is defined (section 6.2): a GitHub Actions-like subset with no arithmetic.
- Example: native tool implementation `src/tools/citations.py` for the research assistant.

### Changed
- A `remote-agent` step that cannot reach its agent now fails the step (so `onError` applies) instead of failing the whole run.
- Limits stop a run even when a framework catches the tool error (CrewAI, OpenAI Agents SDK, ADK wrap or swallow tool exceptions).
- The research-assistant suite compares with a committed baseline file instead of a `main` git ref, and ships offline fixtures.
- `scripts/validate_examples.py` now uses the SDK and runs every validation pass.
- The project now lives at `imbibe-ai/uaps` (renamed from `imbibe-ai/agent-spec`; GitHub redirects the old address).

## [0.0.1] - Phase 1

### Added
- Competitive and gap analysis, proposed architecture, project structure, draft `v1alpha1` schemas for Project, Agent, Skill (Agent Skills mirror), Tool, Workflow and EvalSuite, the research-assistant example and schema tests.
