# Architecture

This document describes the reference implementation in `src/uaps`. The design rationale and the research behind it are in [docs/proposal/03-architecture.md](docs/proposal/03-architecture.md); the normative rules are in [SPECIFICATION.md](SPECIFICATION.md).

## Layers

```mermaid
flowchart TB
  CLI["cli (Typer)<br/>init · add-* · validate · evaluate · build"] --> SDK
  subgraph SDK["uaps (SDK)"]
    L[loader<br/>discovery + schema pass] --> M[models<br/>Pydantic v2]
    V[validator<br/>structure · cross-refs · hygiene] --> L
    X[expressions<br/>${{ }} parser + evaluator]
    G[graph<br/>DAG helpers]
    P[policy<br/>effective approvals]
    V --> X & G & P
  end
  RT["runtime<br/>reference orchestrator"] --> SDK
  ADP["adapters (entry points)<br/>langgraph · openai-agents · crewai · google-adk"] --> SDK & RT
  EVAL["evaluation<br/>runner + metrics + reports"] --> SDK & ADP
  S[(schemas/v1alpha1<br/>JSON Schema in YAML)] --> L
```

| Module | Responsibility |
|---|---|
| `uaps.schema` | Finds the bundled schemas, builds `jsonschema` validators with cross-file `$ref` resolution, exports `.schema.json` files. |
| `uaps.loader` | Finds the project root, discovers documents by `apiVersion` and `kind`, runs validation pass 1 (JSON Schema), builds typed models, loads skills and prompts. Returns a `ProjectBundle`. |
| `uaps.models` | Pydantic v2 models, one module per kind. snake_case in Python, camelCase in YAML, `x-` extensions kept in `extensions` and written back unchanged. |
| `uaps.refs` | Parses typed references (`agent:`, `tool:`, `mcp:`, `prompt:…@version`, …). |
| `uaps.validator` | Passes 2–4: naming, embedded schemas, reference resolution, approval direction, workflow DAG and expression scoping, eval checks, inline-secret detection. |
| `uaps.expressions` | The `${{ }}` language: tokenizer, recursive-descent parser, evaluator, renderer. No `eval`, no attribute access to private names. |
| `uaps.graph` | Cycle detection, topological waves, ancestors and descendants of workflow steps. |
| `uaps.policy` | Effective approval rule for every agent–tool binding. |
| `uaps.diagnostics` | `Diagnostic` with stable codes (`AS###`), severity, file and location. |
| `uaps.scaffold` | `init` and `add-*`: writes documents from templates so a new project validates with no warnings; binds tools and skills to agents with ruamel.yaml so comments survive. |
| `uaps.lifecycle` | Reads `specs/` and reports each feature's stage (Constitution → Release) and requirement coverage. |
| `uaps.cli` | The Typer app behind `uaps`. Thin: every command calls an SDK function. |
| `uaps.runtime` | The reference runtime every target shares: `Engine` (agent runs, workflow steps, human steps, state, expressions, error policies), the portable tool layer (validation, approvals, call limits, tracing), guardrails, the MCP client, long-term memory, knowledge retrieval (chunking, BM25, embeddings), model and secret resolution, and scripted models for tests. |
| `uaps.evaluation` | The built-in eval runner: runs a suite's dataset on a build target, scores with built-in or plugin metrics, applies thresholds, pass^k, budgets and baselines, and writes JSON, JUnit and Markdown reports with OpenTelemetry `gen_ai.evaluation.*` records. |
| `uaps.conformance` | The conformance suite: a bundled project and 32 scenarios every build target must pass. |
| `uaps.a2a`, `uaps.serve` | A2A 1.0 Agent Cards, the JSON-RPC handler and client (1.0 and 0.3), and the standard-library HTTP server behind `uaps serve`. |
| `uaps.deploy` | `uaps deploy render`: Docker Compose and Kubernetes files for a `Deployment`. |
| `uaps.oracle` | Export to and import from Oracle's Open Agent Specification JSON. |
| `uaps.adapters` | Build targets: a support table per portable feature, portability checks (AS700–AS703), the build folder writer, and one executor per framework (LangGraph, OpenAI Agents SDK, CrewAI, Google ADK, plus the scripted reference target). |



## Validation passes

1. **Schema** (loader): each document against its kind's JSON Schema; SKILL.md frontmatter against the Agent Skills mirror. Documents that fail are reported and left out of the bundle, so later passes only see well-formed input.
2. **Structure**: names match files and folders; embedded input/output schemas are valid JSON Schema 2020-12.
3. **Cross-references**: every reference resolves; approvals only get stricter; workflow `needs` form a DAG; expressions parse and read only upstream steps, declared state and declared workflow inputs; `with` keys exist in the target's input schema and literals match it; eval targets, judges, datasets and requirement ids exist.
4. **Hygiene**: values that look like inline secrets; `${VAR}` and `secret:` references that no environment declares.

## Design decisions

- **JSON Schema is normative; Pydantic is a typed view.** Other languages can implement UAPS from the schemas alone. The models are tested against the schemas by round-tripping every example document unchanged.
- **Discovery by `apiVersion` + `kind`, not by file name.** Datasets and other tools' YAML can live next to UAPS files without being misread.
- **An expression language of our own, kept tiny.** CEL was the leading candidate in Phase 1. A GitHub Actions-like subset was chosen instead because it needs no dependency, reads familiarly, and can be translated into any target's condition mechanism. It can be swapped for CEL in a later apiVersion because the surface is a subset of what CEL expresses.
- **MCP tool side effects are declared in the manifest** (`toolPolicies`). MCP reports tool annotations only at run time, and annotations are hints, so a static validator needs a declaration; undeclared tools are treated as `external`.
- **Stable diagnostic codes** so CI, editors and docs can refer to rules.

## Running on a framework

```mermaid
flowchart LR
  P[ProjectBundle] --> E[Engine<br/>workflow steps · human steps · state · guardrails · I/O contracts]
  E -->|one agent run| X[Executor<br/>LangGraph · OpenAI Agents · CrewAI · ADK]
  X --> F[(framework agent + model)]
  F -->|tool call| W[framework tool wrapper]
  W --> T[PortableTool.call<br/>validate · approve · count · trace]
  T --> I[native Python · HTTP · MCP]
```

- The **engine** owns everything the specification defines. A target only runs one agent at a time, so human steps, `when`, `loop`, `writes`, `onError`, guardrails and input/output schemas behave the same everywhere.
- The **portable tool layer** is the one place tools run. Each framework wraps `PortableTool` in its own tool type, so effective approvals (SPECIFICATION.md §5.2) and call limits are enforced the same way on every target.
- **LangGraph** subclasses the engine so workflows compile to a native `StateGraph` (parallel branches, joins, `interrupt()` for human steps, nested graphs), with each node calling `Engine.execute_step`.
- **Handoffs** are native on the OpenAI Agents SDK and Google ADK and emulated as `transfer_to_<agent>` tools on LangGraph and CrewAI.
- **Scripted models** (`uaps.runtime.testing.Script`) replace the LLM on every target, so the same scenario can be run on all of them without network access.

`uaps build` writes `build/<target>/` with a copy of the project, `app.py`, `requirements.txt`, a `Dockerfile` and a build report (JSON and Markdown) listing every emulated feature, every effective tool approval and every permission the target cannot enforce. See [docs/portability.md](docs/portability.md) and [docs/adapters.md](docs/adapters.md).

## Extension points

- `x-<target>` keys in documents (read only by that target's adapter).
- Adapter plugins: Python entry points in the `uaps.adapters` group; see [docs/adapters.md](docs/adapters.md).
- Eval runner plugins: entry points in the `uaps.runners` group; a plugin object has `name` and `metrics()` returning `{metric name: async fn(metric, case_run, ctx) -> Score}`. See [docs/evaluation.md](docs/evaluation.md).
