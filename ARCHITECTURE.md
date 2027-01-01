# Architecture

This document describes the reference implementation in `src/agent_spec`. The design rationale and the research behind it are in [docs/proposal/03-architecture.md](docs/proposal/03-architecture.md); the normative rules are in [SPECIFICATION.md](SPECIFICATION.md).

## Layers

```mermaid
flowchart TB
  CLI["cli (Typer)<br/>init · add-* · validate · evaluate · build"] --> SDK
  subgraph SDK["agent_spec (SDK)"]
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
| `agent_spec.schema` | Finds the bundled schemas, builds `jsonschema` validators with cross-file `$ref` resolution, exports `.schema.json` files. |
| `agent_spec.loader` | Finds the project root, discovers documents by `apiVersion` and `kind`, runs validation pass 1 (JSON Schema), builds typed models, loads skills and prompts. Returns a `ProjectBundle`. |
| `agent_spec.models` | Pydantic v2 models, one module per kind. snake_case in Python, camelCase in YAML, `x-` extensions kept in `extensions` and written back unchanged. |
| `agent_spec.refs` | Parses typed references (`agent:`, `tool:`, `mcp:`, `prompt:…@version`, …). |
| `agent_spec.validator` | Passes 2–4: naming, embedded schemas, reference resolution, approval direction, workflow DAG and expression scoping, eval checks, inline-secret detection. |
| `agent_spec.expressions` | The `${{ }}` language: tokenizer, recursive-descent parser, evaluator, renderer. No `eval`, no attribute access to private names. |
| `agent_spec.graph` | Cycle detection, topological waves, ancestors and descendants of workflow steps. |
| `agent_spec.policy` | Effective approval rule for every agent–tool binding. |
| `agent_spec.diagnostics` | `Diagnostic` with stable codes (`AS###`), severity, file and location. |
| `agent_spec.scaffold` | `init` and `add-*`: writes documents from templates so a new project validates with no warnings; binds tools and skills to agents with ruamel.yaml so comments survive. |
| `agent_spec.lifecycle` | Reads `specs/` and reports each feature's stage (Constitution → Release) and requirement coverage. |
| `agent_spec.cli` | The Typer app behind `agent-spec`. Thin: every command calls an SDK function. |

Later phases add `runtime`, `adapters`, `evaluation` and `conformance`; each section below is filled in by the pull request that adds it.

## Validation passes

1. **Schema** (loader): each document against its kind's JSON Schema; SKILL.md frontmatter against the Agent Skills mirror. Documents that fail are reported and left out of the bundle, so later passes only see well-formed input.
2. **Structure**: names match files and folders; embedded input/output schemas are valid JSON Schema 2020-12.
3. **Cross-references**: every reference resolves; approvals only get stricter; workflow `needs` form a DAG; expressions parse and read only upstream steps, declared state and declared workflow inputs; `with` keys exist in the target's input schema and literals match it; eval targets, judges, datasets and requirement ids exist.
4. **Hygiene**: values that look like inline secrets; `${VAR}` and `secret:` references that no environment declares.

## Design decisions

- **JSON Schema is normative; Pydantic is a typed view.** Other languages can implement Agent Spec from the schemas alone. The models are tested against the schemas by round-tripping every example document unchanged.
- **Discovery by `apiVersion` + `kind`, not by file name.** Datasets and other tools' YAML can live next to Agent Spec files without being misread.
- **An expression language of our own, kept tiny.** CEL was the leading candidate in Phase 1. A GitHub Actions-like subset was chosen instead because it needs no dependency, reads familiarly, and can be translated into any target's condition mechanism. It can be swapped for CEL in a later apiVersion because the surface is a subset of what CEL expresses.
- **MCP tool side effects are declared in the manifest** (`toolPolicies`). MCP reports tool annotations only at run time, and annotations are hints, so a static validator needs a declaration; undeclared tools are treated as `external`.
- **Stable diagnostic codes** so CI, editors and docs can refer to rules.

## Extension points

- `x-<target>` keys in documents (read only by that target's adapter).
- Adapter plugins: Python entry points in the `agent_spec.adapters` group (Phase 6).
- Eval runner plugins: entry points in the `agent_spec.runners` group (Phase 7).
