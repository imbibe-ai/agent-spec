# 03 · Proposed architecture and specification boundaries

> Status: **Phase 1 proposal for review.** Nothing here is implemented yet.

## 1. Position in one sentence

Agent Spec is a **project-level manifest and validation layer** that composes existing open standards (AGENTS.md, Agent Skills, MCP, A2A, OpenTelemetry GenAI, Spec Kit) and builds to existing runtimes (LangGraph, OpenAI Agents SDK, CrewAI, Google ADK), adding only what none of them define: the manifest, cross-references, permissions, evaluation definitions and a portability contract.

## 2. Layers

```mermaid
flowchart TB
  subgraph L4["Lifecycle (Spec Kit preset + extension)"]
    C[Constitution] --> S[Specify] --> Q[Clarify] --> P[Plan] --> T[Tasks] --> I[Implement] --> E[Evaluate] --> R[Release]
  end

  subgraph L3["Agent Spec documents (this project)"]
    PJ[Project manifest<br/>agent-project.yaml]
    AG[Agent]
    WF[Workflow]
    TL[Native tool]
    EV[Eval suite]
    PO[Policy]
    RG[RAG pipeline]
    DP[Deployment]
  end

  subgraph L2["Reused standards, unchanged"]
    AM[AGENTS.md]
    SK[Agent Skills<br/>SKILL.md]
    MCP[MCP servers]
    A2A[A2A Agent Card]
    OT[OpenTelemetry GenAI]
    PR[Dotprompt / Prompty / Markdown]
  end

  subgraph L1["Reference tooling (Python)"]
    SDK[SDK: load + typed models]
    VAL[Validator: schema + cross-refs]
    CLI[CLI: init, add-*, validate, evaluate, build]
    ADP[Adapter plugins]
    RUN[Eval runner plugins]
  end

  subgraph L0["Targets"]
    LG[LangGraph]
    OA[OpenAI Agents SDK]
    CR[CrewAI]
    ADK[Google ADK]
    OAS[Oracle Agent Spec export]
  end

  L4 --> L3
  PJ --> AG & WF & TL & EV & PO & RG & DP
  AG --> SK & MCP & PR
  AG -. generates .-> A2A
  EV -. reports as .-> OT
  L3 --> L1
  ADP --> LG & OA & CR & ADK & OAS
```

## 3. Document model

Every Agent Spec file uses one envelope, borrowed from Kubernetes because it is familiar, versionable and lets many kinds share one loader:

```yaml
apiVersion: agentspec.imbibe.ai/v1alpha1
kind: Agent            # Project | Agent | Workflow | Tool | EvalSuite | Policy | Pipeline | Deployment
metadata:
  name: researcher     # lowercase, hyphens; same rules as Agent Skills names
  version: 0.1.0       # semver of this component
  description: ...
  labels: {}
  annotations: {}      # free-form, namespaced keys
spec: { ... }          # kind-specific
```

Why not reuse Oracle's `agentspec_version` + `component_type`? Because a second project using the same keys would make files ambiguous about which specification they follow. A distinct `apiVersion` group avoids that and states the version in every file.

**References** are plain strings that the validator resolves: `agent:researcher`, `tool:web-search`, `skill:literature-review`, `mcp:github/create_issue`, `prompt:researcher-system@1.2.0`, `model:default`, `requirement:REQ-003`.

**Extensions** live under keys that start with `x-` (for example `x-langgraph:` or `x-crewai:`). The core schema allows them at defined points only; adapters read their own and ignore others.

## 4. Specification boundaries

| Spec | Owns | Reuses | Explicitly out of scope |
|---|---|---|---|
| **A. Project** | Manifest, component registry, model aliases, environments, compatibility (`agentspec` version range, Python version), conventions | AGENTS.md, Spec Kit layout | Package management (use `pyproject.toml`) |
| **B. Agent** | Identity, role, instructions reference, model alias, tool/skill bindings, memory settings, I/O contract, permissions, handoffs | Prompt formats, JSON Schema 2020-12 for I/O, A2A Agent Card (generated) | Runtime loop semantics (ReAct etc.) beyond a `strategy` hint |
| **C. Skill** | Where skills come from, version pins, which agents use them, skill-level evals | **Agent Skills, unchanged** (`SKILL.md`) | Any change to `SKILL.md` format |
| **D. Tool** | Native tool metadata, I/O contract, side-effect class, approval rule, error contract; MCP server registry | **MCP** for external tools; JSON Schema 2020-12 | A tool wire protocol |
| **E. Workflow** | Steps, dependencies, sequential/parallel/branch/loop, human approval, handoffs, state keys, error policy | A2A for remote agents; Oracle Flow concepts for export | A general programming language; arbitrary code in YAML |
| **F. Evaluation** | Suites, datasets, metrics by reference, thresholds, budgets, requirement coverage, regression baselines | Runners (promptfoo, RAGAS, DeepEval, Inspect, OpenAI Evals); OTel `gen_ai.evaluation.*` for results | Metric implementations |
| **G. Deployment** | Targets (local, Docker, Kubernetes, cloud), env and secret references, tracing/monitoring settings, version policy | OpenTelemetry, container and K8s conventions | Writing Helm charts or cloud IaC beyond a reference template |
| **H. LLM application** | Prompt registry and versions, RAG pipeline (sources, chunking, embeddings, index, retriever, reranker), context budget, guardrails | Dotprompt/Prompty, OTel | Vector DB wire protocols |
| **Policy** (cross-cutting) | Permission rules, approval gates, data egress, network/filesystem boundaries, content guardrails | MCP tool annotations as inputs | Enforcement inside third-party runtimes (adapters map what they can) |

## 5. Portable core vs extensions

The core includes only what all four initial targets can express, verified per target before it enters the core (the matrix below is our first reading of each framework's docs and still needs adapter spikes to confirm; marked **(inferred)** where unverified).

| Core feature | LangGraph | OpenAI Agents SDK | CrewAI | Google ADK |
|---|---|---|---|---|
| Agent with instructions + model | yes | yes | yes (role/goal/backstory) | yes |
| Function tools with JSON Schema I/O | yes | yes | yes | yes |
| MCP tools | yes (via adapters) **(inferred)** | yes | yes **(inferred)** | yes (`McpToolset`) |
| Sequential steps | yes | yes (code) | yes (sequential process) | yes (`SequentialAgent`) **(inferred)** |
| Parallel steps | yes | partial, in code **(inferred)** | partial **(inferred)** | yes (`ParallelAgent`) **(inferred)** |
| Conditional branch | yes | via handoffs/code | via Flows **(inferred)** | partial **(inferred)** |
| Handoff to another agent | yes | yes (native) | yes (delegation) | yes (`sub_agents`) |
| Human approval step | yes (interrupts) | yes (human in the loop) | partial **(inferred)** | partial **(inferred)** |
| Structured output schema | yes | yes | yes | yes |

Anything not in every column is allowed in the core only if the build for a target that lacks it **fails with a clear message**, never silently drops it. Target-only features go under `x-<target>`.

## 6. Reference tooling (Phases 4–7)

- **SDK** (`agent_spec`): Pydantic v2 models generated from, and tested against, the JSON Schemas; loader that discovers files by `kind`; reference resolver.
- **Validator:** three passes. (1) JSON Schema per file. (2) Cross-references (G2). (3) Delegated checks: Agent Skills rules for `skills/*` (call `skills-ref` if installed, otherwise our own equivalent checks), JSON Schema meta-validation for tool I/O.
- **CLI** (Typer): `init`, `add-agent`, `add-skill`, `add-tool`, `add-workflow`, `add-eval`, `validate`, `evaluate`, `build --target`, `card` (emit A2A Agent Card), `doctor`.
- **Adapters:** Python entry points (`agent_spec.adapters`), one package per target, each declaring the core features it supports so `validate --target X` can warn before `build`.
- **Eval runners:** entry points (`agent_spec.runners`) wrapping promptfoo, RAGAS, DeepEval, Inspect; a built-in minimal runner for exact/regex/JSON-schema checks so the MVP works without extra installs.

## 7. Security defaults

- Every tool must declare a side-effect class (`none`, `read`, `write`, `external`). The schema makes it required, so a tool without one fails validation and cannot be bound to an agent.
- Any tool with `side_effects: write` or `external` requires an approval rule (`always`, `first-use`, `never`) to be declared explicitly.
- Secrets are referenced (`secret:OPENAI_API_KEY`), never inlined; the validator rejects strings that look like keys.
- Network egress and filesystem scope are declared per agent in Policy; adapters map them where the target allows and the build report lists what could not be enforced.
- Skills from remote sources must be pinned to a commit or content hash.

## 8. Assumptions and limitations

- The portability matrix is our first reading of docs, not tested code.
- Spec Kit's extension API has not been prototyped against; if it cannot host Evaluate and Release, those become `agent-spec` CLI commands with Spec Kit-style templates.
- Oracle export is planned, not designed; its node model is richer than our workflow core in places (MapNode, data-flow edges).
- The Policy layer is declarative. Enforcement depends on each runtime; Agent Spec can only report what it could not map.
