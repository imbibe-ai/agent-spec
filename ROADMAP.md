# Roadmap

> Status: **v0.1–v0.3 built.** The MVP (Phases 1–8) is merged, and the v0.1 follow-up, v0.2 and v0.3 are in review as pull requests #12–#14. Publishing to PyPI is the one planned step not taken yet. Dates are left out on purpose.

| Phase | Pull request | Delivered |
|---|---|---|
| 1. Research | #1–#4 (merged) | Competitive and gap analysis, architecture, structure, draft schemas |
| 2–3. Vision, scope, schemas | in #5 | VISION.md, SPECIFICATION.md (v1alpha1), GOVERNANCE.md; schemas final for the MVP kinds |
| 4. SDK + validator | #5 | `uaps` package, Pydantic models, 60 validation rules with codes |
| 5. CLI + scaffolding | #6 | `uaps init`, `add-*`, `new-spec`, `validate`, `status`; lifecycle templates |
| 6. Adapters | #7 | LangGraph, OpenAI Agents SDK, CrewAI, Google ADK; portability matrix; build reports |
| 7. Evaluation | #8 | `uaps evaluate`, built-in metrics, budgets, baselines, reports; conformance suite (27 scenarios at the time, 29 now, passing on all four) |
| 8. Examples | #9 | research-assistant, docs-qa (RAG), refund-approvals (human in the loop); getting-started guide |

The MVP scope below was exceeded in one place: CrewAI and Google ADK targets, planned for v0.2, are in the MVP because the shared runtime made them cheap and the conformance suite keeps them honest.

## MVP (v0.1): "validate and build one real project to two targets"

The smallest release that is useful on its own and proves the idea:

**In scope**

1. Schemas for `Project`, `Agent`, `Tool`, `Workflow`, `EvalSuite` (v1alpha1) plus the Agent Skills frontmatter mirror, published as JSON Schema.
2. Python SDK: load a project, typed Pydantic models, reference resolver.
3. Validator: schema pass, cross-reference pass (every ref resolves, workflow `needs` form a DAG, `writes`/`with` keys exist, tool approval can only get stricter, skill names match folders).
4. CLI: `init`, `add-agent`, `add-skill`, `add-tool`, `add-workflow`, `add-eval`, `validate`.
5. `evaluate` with the built-in runner only (exact-match, contains, regex, json-schema, llm-judge, tool-called; latency and token budgets) and JSON/JUnit reports.
6. Two build targets: **OpenAI Agents SDK** and **LangGraph**, for the portable core only; unsupported features fail the build with a clear message.
7. One end-to-end example (the research assistant) that runs on both targets and passes its eval suite.
8. Docs: README, SPECIFICATION (v1alpha1), ARCHITECTURE, CONTRIBUTING, SECURITY, GOVERNANCE, CHANGELOG.

**Out of the MVP, on purpose**

- CrewAI and Google ADK targets (v0.2).
- `Policy`, `Pipeline` (RAG), `Deployment` kinds (v0.2–v0.3, now built).
- External eval runners (promptfoo, RAGAS, DeepEval, Inspect) (v0.2).
- Spec Kit preset/extension (v0.2).
- A2A Agent Card generation and Oracle Agent Spec export (v0.3).
- Skill registry or remote skill install beyond a pinned git commit.

## Phases

| Phase | Deliverable | Exit test |
|---|---|---|
| **1. Research** *(this PR)* | Competitive and gap analysis, architecture, boundaries, folder structure, draft schemas, roadmap | Reviewed and agreed; decisions D1–D3 settled |
| **2. Vision and scope** | VISION.md, terminology, SPECIFICATION.md skeleton, governance draft | Terminology used consistently across docs |
| **3. Schemas** | v1alpha1 schemas final for MVP kinds; Policy/Pipeline/Deployment drafts; JSON Schema published | Example projects validate; negative tests for each rule |
| **4. SDK + validator** | `uaps` package, Pydantic models, cross-reference pass | 100% of schema rules and cross-ref rules covered by tests |
| **5. CLI + scaffolding** | Typer CLI, `init` templates (incl. AGENTS.md), `add-*` commands | `uaps init x && uaps validate` passes in CI |
| **6. Adapters** | OpenAI Agents SDK and LangGraph builders; portability matrix as generated docs | Example runs on both targets with identical eval results within tolerance |
| **7. Evaluation** | Built-in runner, budgets, regression baselines, OTel `gen_ai.evaluation.*` export; conformance suite for adapters | Adapters pass the conformance suite |
| **8. Examples** | Research assistant, a RAG Q&A app, a human-approval workflow | Each example documented and green in CI |

## After the MVP

- **v0.2** *(built)*: promptfoo and RAGAS runner plugins; a Spec Kit extension adding Evaluate and Release stages (Spec Kit calls add-ons that add commands extensions, so it is one instead of a preset); Policy kind; native workflow graphs on ADK 2 and CrewAI Flows; long-term memory. (`maxTokensPerRun` is enforced since the v0.1 follow-up.)
- **v0.3** *(built)*: Pipeline (RAG) and Deployment kinds; Docker Compose and Kubernetes files from `uaps deploy render`; A2A 1.0 Agent Cards, `uaps serve` and an A2A client for remote agents; Oracle Agent Spec export and import with round-trip tests checked against Oracle's own SDK.
- **v1.0:** Stable `v1` apiVersion, deprecation policy modeled on MCP's (minimum 12 months), independent governance.

## Decisions needed before Phase 2

- **D1 Naming** (Oracle already publishes "Open Agent Specification (Agent Spec)"): **decided.** The project is Universal Agent Project Spec (UAPS), with `uaps` as the Python package and CLI.
- **D2 Agent/workflow format**: own small core with Oracle export (proposed) or adopt Oracle's format.
- **D3 Lifecycle**: extend Spec Kit (proposed) or build our own.

Until D2 and D3 are decided, the implementation follows the proposed options: agents and workflows use our own small core, and lifecycle templates stay compatible with Spec Kit's layout.

- **Home repo**: settled. The project lives at [`imbibe-ai/uaps`](https://github.com/imbibe-ai/uaps); it moved there from a personal repository and was renamed from `agent-spec` to `uaps` with its history, issues and pull requests.
