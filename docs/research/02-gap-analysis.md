# 02 · Gap analysis

> Status: **Phase 1 draft for review.** Built on [01-competitive-analysis.md](01-competitive-analysis.md). Where a gap is our reading rather than something a source states, it is marked **(inferred)**.

## The agentic software lifecycle, and who covers each part

| Stage / concern | Covered by | Coverage | Gap |
|---|---|---|---|
| Coding-agent context | AGENTS.md | Strong | None. Reuse as is. |
| Constitution, specify, plan, tasks, implement | Spec Kit | Strong, general-purpose | No agent-specific templates, no Evaluate or Release gate tied to typed artifacts. |
| Agent definition | Oracle Agent Spec, ADK Agent Config, CrewAI YAML | Good but fragmented | Three-plus formats; none carries a permission model or links to evals. |
| Workflow / orchestration | Oracle Agent Spec Flows, MS Declarative Workflows, LangGraph (code) | Good but fragmented | Human approval and handoffs are modeled differently everywhere. |
| Skills | Agent Skills | Strong for packaging | No dependency, version pinning, registry or skill-level eval convention. |
| Tools | MCP | Strong for the wire protocol | No project-level statement of *which agent may call which tool, with what approval* **(inferred)**. |
| Agent-to-agent | A2A | Strong | Nothing generates Agent Cards from a project definition **(inferred)**. |
| Prompts | Dotprompt, Prompty | Moderate | Two formats; no project-level prompt registry or versioning link to evals. |
| RAG pipelines | None found | Weak | No portable declaration of sources, chunking, embedding, index, retriever, reranker. |
| Evaluation | promptfoo, OpenAI Evals, Inspect, DeepEval, RAGAS | Many tools, no shared format | No tool-neutral eval definition; no link from a requirement to the eval that proves it. |
| Tracing and cost | OpenTelemetry GenAI semconv | Good (Development stability) | Reuse names; nothing to add except sensible defaults. |
| Deployment | Framework-specific (`langgraph.json`, ADK CLI, etc.) | Framework-specific | No neutral deployment descriptor for an agent app. |
| Project manifest | — | **None found** | Nothing declares "this app = these agents + skills + tools + prompts + models + evals + policies + targets" and validates that they fit. |

## The gaps Agent Spec should own

**G1 · A project manifest that composes existing standards.** One `agent-project.yaml` that lists the app's components by reference (skills as Agent Skills folders, tools as MCP servers or native tool specs, prompts as Dotprompt/Prompty/Markdown files) and that a validator can check end to end: every tool an agent names exists, every skill folder passes Agent Skills rules, every model alias resolves, every requirement has an eval. **(Inferred)** no surveyed project does this.

**G2 · Cross-reference validation.** Today each format validates itself. Nothing checks that the pieces agree with each other (an agent referencing a tool no server provides, a workflow step reading an output no step writes, a skill needing a tool its agent is not permitted to use).

**G3 · An explicit permission and trust model.** MCP tool annotations are hints; Agent Skills `allowed-tools` is experimental; frameworks handle approval in code. A portable, declarative layer for *who may call what*, *what needs human approval*, *what data may leave*, and *what the network/filesystem boundary is* is missing, and it is the part security reviewers ask for first.

**G4 · A tool-neutral evaluation definition with traceability.** A suite that says: this dataset, these metrics (by name, from whichever runner), these thresholds, these budgets (latency, tokens, cost), and these requirements it covers (`REQ-012`). Results reported with OpenTelemetry `gen_ai.evaluation.*` names so any backend can chart them.

**G5 · Agent-specific stages on top of Spec Kit.** Spec Kit ends at implement/converge. An agentic app needs an Evaluate gate (run the suites, block on regressions) and a Release step (build per target, emit Agent Cards, bump versions). These belong in a Spec Kit extension plus the `agent-spec` CLI.

**G6 · A portable core with declared loss.** Adapters to LangGraph, OpenAI Agents SDK, CrewAI and ADK exist in pieces (Oracle has three of them). What is missing is an explicit, published **portability matrix**: which features of the core every target supports, which need a `x-<target>` extension, and which the build refuses rather than silently drops.

**G7 · RAG and LLM-application configuration.** Conventional LLM apps (not agents) have no neutral way to declare a retrieval pipeline. This is a smaller, well-bounded area where a schema adds value.

## What Agent Spec should *not* do

- Define a new tool protocol (use MCP).
- Define a new skill format (use Agent Skills).
- Define a new agent-to-agent protocol (use A2A).
- Define new trace attribute names (use OpenTelemetry GenAI).
- Build a runtime or orchestrator (generate code for existing ones).
- Re-implement eval metrics (call existing runners).
- Fork Spec Kit (extend it).

## Risks

- **Overlap with Oracle's Agent Spec** is real for agents and flows. If the core drifts from Oracle's concepts, export becomes lossy and the community sees two competing formats. Mitigation: build the Oracle export adapter early (Phase 6) and test round trips.
- **Name confusion** (see D1 in the competitive analysis).
- **Moving targets.** MCP's 2026-07-28 revision removed sessions and the initialize handshake; OpenTelemetry GenAI names are still *Development*. Agent Spec should reference these by version and avoid copying their fields.
- **Adapter depth.** A portable core that tries to cover everything becomes the lowest common denominator. Mitigation: small core, explicit extensions, build fails loudly on unsupported features.
