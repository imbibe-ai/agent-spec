# 01 · Competitive analysis

> Status: **Phase 1 draft for review.** Sources were read on 2027-01-01; some pages were served from copies cached between Oct and Dec 2026 (noted per row in [Sources](#sources)). Statements marked **(inferred)** are our reading, not a claim made by the project itself.

This document answers four questions for each standard or framework the brief names:

1. What does it standardize?
2. What formats and schemas already exist?
3. What can Agent Spec reuse without modification?
4. Where does it stop?

The gap analysis that builds on this is in [02-gap-analysis.md](02-gap-analysis.md).

---

## Headline findings

1. **The name "Agent Spec" is already in use.** Oracle publishes the *Open Agent Specification (Agent Spec)* at `oracle/agent-spec`, with the `pyagentspec` Python SDK (26.3.1 on PyPI) and an arXiv paper ([2510.04173](https://arxiv.org/html/2510.04173v4)). Separately, `prime-vector/open-agent-spec` ships an `open-agent-spec` package (1.6.2) and `datalayer/agentspecs` ships `agentspecs`. The PyPI name `agent-spec` is free today. See [decision D1](#decisions-this-raises).
2. **Agent and workflow definition is already well covered.** Oracle's Agent Spec defines portable Agents and Flows with adapters for LangGraph, AutoGen and CrewAI. Google ADK (Agent Config), CrewAI (YAML/JSONC) and Microsoft Agent Framework (Declarative Workflows 1.0, July 2026) each ship their own declarative format. Writing yet another agent DSL would duplicate work.
3. **Tools, skills, coding-agent instructions and agent-to-agent discovery are settled.** MCP (tools), Agent Skills (skills), AGENTS.md (coding-agent context) and A2A (agent discovery and tasks) are all open and widely adopted. AGENTS.md and A2A now sit under the Linux Foundation's Agentic AI Foundation (AAIF) alongside MCP.
4. **Spec-driven development exists but is general-purpose.** GitHub Spec Kit (MIT) gives a Constitution → Specify → Plan → Tasks → Implement flow across 41+ coding agents, with presets and extensions. It does not model agents, tools, evals or deployment.
5. **Evaluation has no shared format.** promptfoo, OpenAI Evals, Inspect AI, DeepEval and RAGAS each use their own config and result formats. OpenTelemetry's GenAI conventions define `gen_ai.evaluation.*` attributes for *reporting* results, which is the closest thing to a shared contract.
6. **Nothing we found ties these together at the project level**: one manifest that says which agents, skills, tools, prompts, models, evals, policies and deployment targets make up an application, and validates that they fit. This is the most defensible space for Agent Spec **(inferred from the sources below; we did not survey every project on GitHub)**.

---

## Comparison matrix

| Project | Standardizes | Format | Governance / license | Reuse in Agent Spec |
|---|---|---|---|---|
| **GitHub Spec Kit** | Spec-driven dev lifecycle for coding agents | Markdown artifacts, slash commands, `specify` CLI | GitHub, MIT | Reuse lifecycle; ship as a Spec Kit *preset/extension* |
| **Agent Skills** (agentskills.io) | Packaging of reusable skills | `SKILL.md` with YAML frontmatter + `scripts/`, `references/`, `assets/` | Open spec, `skills-ref` validator | Reuse **unchanged** |
| **AGENTS.md** | Project context for coding agents | Plain Markdown, no schema | AAIF (Linux Foundation) | Reuse **unchanged** |
| **MCP** | Tool, resource and prompt exposure by servers | JSON-RPC; tool `inputSchema`/`outputSchema` in JSON Schema 2020-12 | AAIF (Linux Foundation) | Reuse **unchanged** for external tools |
| **A2A** | Agent discovery, tasks, messaging between agents | Agent Card JSON at `/.well-known/agent-card.json`; JSON-RPC, gRPC, HTTP+JSON | AAIF (Linux Foundation), v1.0 frozen 2026-03-12 | Generate Agent Cards from agent specs |
| **Open Agent Specification** (Oracle) | Portable Agents and Flows | JSON/YAML, `agentspec_version`, `component_type`, `$component_ref` | Oracle, Apache-2.0 or UPL-1.0 | Interchange target: import/export, don't fork |
| **OpenAI Agents SDK** | Runtime: agents, handoffs, guardrails, sessions, tracing | Python code only | OpenAI | Adapter target |
| **LangGraph** | Runtime: stateful graphs | Code; `langgraph.json` for deployment only | LangChain | Adapter target |
| **CrewAI** | Runtime: crews, tasks, flows | `agents.yaml`/`tasks.yaml`, newer JSONC | CrewAI | Adapter target |
| **Google ADK** | Runtime + Agent Config YAML | YAML with published JSON Schema | Google | Adapter target; study its schema |
| **Microsoft Agent Framework** | Runtime + declarative workflows | YAML `kind: Workflow`, Power Fx expressions | Microsoft | Adapter target (later phase) |
| **OpenTelemetry GenAI semconv** | Trace and metric names for LLM/agent calls | Attribute names, status *Development* | CNCF / OpenTelemetry | Reuse **unchanged** for tracing and eval results |
| **Eval tools** (promptfoo, OpenAI Evals, Inspect, DeepEval, RAGAS) | Each its own eval config and metrics | YAML+JSONL (promptfoo, OpenAI Evals) or Python | Various | Call as *runners*; don't re-implement metrics |
| **Prompt formats** (Dotprompt, Prompty) | Prompt files with model config frontmatter | YAML frontmatter + template body | Google / Microsoft | Accept as prompt file formats |

---

## Per-project notes

### GitHub Spec Kit

- **Standardizes:** a spec-driven workflow run from inside a coding agent. Commands are `/speckit-constitution`, `/speckit-specify`, `/speckit-plan`, `/speckit-tasks`, `/speckit-implement` and `/speckit-converge`. Clarification, checklists and consistency analysis are covered in its walkthrough. Bug fixing and idea assessment ship as bundled extensions.
- **Formats:** Markdown artifacts per phase; project state under `.specify/` (for example `.specify/memory`, `.specify/bugs/<slug>/`). CLI is `specify` (`uv tool install specify-cli`, Python 3.11+).
- **Extensibility:** presets (adapt templates, terminology, methodology) and extensions (add commands, quality gates, processes); also integrations, workflows, bundles and catalogs. 43 integration options (41 coding agents plus `generic` and `none`).
- **Reuse:** the lifecycle the brief asks for (Constitution → Specify → Clarify → Plan → Tasks → Implement) already exists here. Agent Spec should add what is agent-specific (Evaluate and Release gates, agent/tool/eval templates) **as a Spec Kit preset or extension** rather than fork it. **(Inferred)** that the extension API can carry our Evaluate and Release stages; we have not built one yet.
- **Stops at:** it knows nothing about agents, tools, models, evals or deployment as typed objects.

### Agent Skills (agentskills.io)

- **Standardizes:** a skill is a directory with a required `SKILL.md`. Frontmatter: `name` (required, 1–64 chars, lowercase `a-z0-9` and single hyphens, must match the folder name), `description` (required, 1–1024 chars), optional `license`, `compatibility` (≤500 chars), `metadata` (string→string map) and experimental `allowed-tools` (space-separated). Optional `scripts/`, `references/`, `assets/`.
- **Progressive disclosure:** metadata (~100 tokens) loaded at startup, body (<5000 tokens recommended, <500 lines) on activation, resources on demand.
- **Validation:** `skills-ref validate ./my-skill`.
- **Reuse:** unchanged. Agent Spec adds nothing inside `SKILL.md`. Discovery, version pinning and dependencies go in the project manifest, and any extra hints go under `metadata` with namespaced keys, which the spec explicitly allows.
- **Stops at:** no dependency, versioning, registry or evaluation conventions.

### AGENTS.md

- **Standardizes:** a Markdown file at the repo root (and nested in subprojects) giving coding agents build, test and convention guidance. No required fields. Nearest file wins; the user's prompt overrides all.
- **Adoption:** the site lists 20+ supporting tools (Codex, Cursor, Copilot coding agent, Gemini CLI, Jules, Windsurf and others) and says over 60k open-source projects use it. Stewarded by AAIF.
- **Reuse:** unchanged. Agent Spec's scaffolder writes an AGENTS.md that points coding agents at the manifest, the specs folder and `agent-spec validate`.
- **Stops at:** unstructured by design; it is for *coding* agents, not for defining the agents you build.

### Model Context Protocol (MCP)

- **Standardizes:** how servers expose tools, resources and prompts to clients over JSON-RPC (stdio, Streamable HTTP). Tool `inputSchema` and `outputSchema` accept any JSON Schema 2020-12 keywords.
- **Current revision:** `2026-07-28` (previous `2025-11-25`). Big changes: stateless protocol (no `initialize` handshake; version and capabilities in each request's `_meta`), new `server/discover`, `subscriptions/listen`, multi round-trip requests (`InputRequiredResult`), tasks moved to an official extension, Roots/Sampling/Logging deprecated, OpenTelemetry trace context in `_meta`, a 12-month deprecation policy.
- **Reuse:** unchanged for any tool that lives outside the app. Agent Spec references MCP servers and tool names; it does not redefine tool wire formats. Native (in-process) tools reuse the same JSON Schema 2020-12 input/output shape so they can be exposed over MCP later without change.
- **Stops at:** which agent may call which tool, with what approval, is left to the host. MCP tool annotations are hints, not a permission model.

### Agent-to-Agent Protocol (A2A)

- **Standardizes:** agent discovery and interaction between independent agents. Agent Card fields include `name`, `description`, `provider`, `version`, `capabilities` (`streaming`, `pushNotifications`, `extendedAgentCard`), `defaultInputModes`/`defaultOutputModes`, `skills` (id, name, description, tags, examples, modes) and `supportedInterfaces` (replacing `url` in v0.3). Nine task states, three equivalent transports, `A2A-Version` header.
- **Governance:** donated to the Linux Foundation June 2025, v1.0 frozen 2026-03-12, moved into AAIF 2026-08-17, 150+ organizations.
- **Reuse:** unchanged. Agent Spec can *generate* an Agent Card from an agent spec and reference remote A2A agents as workflow participants.
- **Stops at:** runtime interop between running agents; it says nothing about how a project is built, tested or released.

### Open Agent Specification (Oracle)

- **Standardizes:** a portable configuration language for Agents and Flows. Components carry `component_type`; top-level `agentspec_version`; `$component_ref:{ID}` references; JSON Schema inputs/outputs; `metadata` for GUI data.
- **Flows:** directed, possibly cyclic graphs with `start_node`, `nodes`, `control_flow_connections`, `data_flow_connections`. Node types: LLMNode, APINode, AgentNode, FlowNode, MapNode, StartNode, EndNode, BranchingNode, ToolNode, InputMessageNode, OutputMessageNode.
- **Tools:** ServerTool, ClientTool, RemoteTool, MCPTool. No executable code in the spec.
- **Runtimes:** WayFlow (Oracle's reference runtime); adapters in `pyagentspec` for LangGraph, AutoGen and CrewAI.
- **Evaluation:** the paper uses Agent Spec as a harness to compare frameworks (accuracy, latency, Pass^k), but does not define an evaluation file format.
- **Listed as future extensions:** memory, planning, datastores, remote agents via A2A.
- **Reuse:** this is the closest existing work to sections B (Agent) and E (Workflow) of the brief. Agent Spec should treat it as an **interchange format** (import and export) and keep its own agent/workflow schema small. See [decision D2](#decisions-this-raises).
- **Stops at:** project structure, lifecycle, skills, evaluation files, policies, deployment.

### OpenAI Agents SDK

- **Standardizes:** nothing declarative. Python runtime concepts: Agent, Runner, tools (function, MCP, hosted), handoffs and agents-as-tools, input/output guardrails, human in the loop, sessions, tracing, sandbox agents, realtime and voice agents. Provider-agnostic (Responses, Chat Completions, "100+ other LLMs", optional LiteLLM and any-llm).
- **Reuse:** a build target. Its concepts map cleanly to a portable core (instructions, tools, handoffs, guardrails).

### LangGraph

- **Standardizes:** nothing declarative for graphs. Graphs are built in code (`StateGraph`, `add_node`, `add_edge`, `compile()`). `langgraph.json` only wires deployment: `dependencies`, `graphs` (`"path/file.py:variable"`), `env`, `dockerfile_lines`.
- **Reuse:** a build target. Our generator would emit Python that builds the graph plus a `langgraph.json`.

### CrewAI

- **Standardizes:** framework-specific YAML (`config/agents.yaml` with role, goal, backstory, llm, tools; `config/tasks.yaml`), used with the `@CrewBase` decorator. New projects use JSONC (`crew.jsonc`).
- **Reuse:** a build target. Its role/goal/backstory model maps to our agent `role` and `instructions`.

### Google ADK

- **Standardizes:** ADK's own Agent Config YAML (`agent_class`, `name`, `model` or `model_code`, `description`, `instruction`, `tools`, `sub_agents` via `config_path`), with a published JSON Schema (`AgentConfig.json`). Python 1.11.0+ and Java 0.3.0+ (experimental in Java). `LangGraphAgent` and `A2aAgent` not yet supported in config; not all tools supported.
- **Reuse:** a build target; the easiest one to emit because it is already YAML.

### Microsoft Agent Framework

- **Standardizes:** Declarative Workflows 1.0 (July 2026): `kind: Workflow`, a `trigger`, a list of `actions` (`InvokeAzureAgent`, `If`, …), Power Fx expressions, human in the loop, checkpoint/resume. Python `agent-framework-declarative` and .NET packages.
- **Reuse:** a later build target. Not in the brief's initial four.

### OpenTelemetry GenAI semantic conventions

- **Standardizes:** span and attribute names for LLM and agent operations. `gen_ai.operation.name` values include `chat`, `create_agent`, `invoke_agent`, `invoke_workflow`, `execute_tool`, `retrieval`, `embeddings`. Usage attributes `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens` and cache/reasoning variants. Evaluation attributes `gen_ai.evaluation.name`, `gen_ai.evaluation.score.value`, `gen_ai.evaluation.score.label`, `gen_ai.evaluation.explanation`. All at *Development* stability; they moved in late 2026 to a dedicated `semantic-conventions-genai` repository.
- **Reuse:** unchanged. Agent Spec's tracing section and eval result format use these names, so any OTel backend can read them.

### Evaluation tools

- **promptfoo:** YAML, no code; assertions, LLM rubrics, red teaming (OWASP LLM Top 10).
- **OpenAI Evals:** YAML + JSONL datasets; match-based and model-graded.
- **Inspect AI:** Python tasks, `.eval` logs; safety benchmarks.
- **DeepEval:** pytest-based; RAG, bias, toxicity, hallucination metrics.
- **RAGAS:** Python; context precision/recall, faithfulness, answer relevancy.
- **Shared format:** none found. Each writes its own results.
- **Reuse:** Agent Spec's evaluation spec declares *what* to evaluate (dataset, metric, threshold, which requirement it covers) and delegates *how* to a runner plugin. Metrics are referenced by name (`ragas/faithfulness`, `promptfoo/llm-rubric`), not re-implemented.

### Prompt file formats

- **Dotprompt** (Google/Firebase): YAML frontmatter (model config, input/output schema via Picoschema, tools) + Handlebars template.
- **Prompty** (Microsoft): YAML frontmatter + template; PyPI `prompty` 2.0 in alpha/beta.
- **Reuse:** accept both as prompt files; Agent Spec only needs a reference, an id and a version for each prompt.

---

## Decisions this raises

- **D1 · Naming.** Oracle's project is literally "Open Agent Specification (Agent Spec)", is Apache-2.0, has an SDK on PyPI and a paper. Shipping a second "Agent Spec" in the same space will confuse users and search. Options: (a) keep "Agent Spec" as the brand but always write "Imbibe Agent Spec" and use the distinct package/CLI name `agent-spec` (free on PyPI today) and `apiVersion: agentspec.imbibe.ai/…`; (b) rename before the first release. This draft uses option (a) so work can continue, and the README states the relationship openly.
- **D2 · Agent and workflow format.** Either adopt Oracle's Agent Spec as our agent/flow format, or keep a small portable core of our own and export to Oracle's format. This draft proposes the second, because the brief also needs permissions, skills, memory and eval hooks that Oracle's format leaves to extensions, but the core is deliberately close to Oracle's concepts to keep export lossless for the common cases.
- **D3 · Lifecycle.** Build our own lifecycle tooling or extend Spec Kit. This draft proposes extending Spec Kit (preset + extension) and keeping `agent-spec` CLI focused on validate/build/evaluate.

---

## Sources

Read 2027-01-01 unless a cached date is given.

- GitHub Spec Kit site: https://github.github.com/spec-kit/ (cache 2026-12-03)
- GitHub Spec Kit repository: https://github.com/github/spec-kit (cache 2026-12-09)
- Agent Skills specification: https://agentskills.io/specification.md
- AGENTS.md: https://agents.md/ (cache 2026-12-31)
- MCP changelog for revision 2026-07-28: https://modelcontextprotocol.io/specification/latest/changelog
- A2A v1.0 builder's guide (AAIF): https://aaif.io/blog/a2a-v1-0-a-builder-s-guide-part-1-discovery-tasks-and-clients
- Open Agent Specification docs: https://oracle.github.io/agent-spec/docs_home.html
- Open Agent Specification repository: https://github.com/oracle/agent-spec (cache 2026-11-14)
- Open Agent Specification paper: https://arxiv.org/html/2510.04173v4 (cache 2026-11-02)
- prime-vector Open Agent Spec: https://github.com/prime-vector/open-agent-spec (cache 2026-11-10)
- PyPI package metadata for `agent-spec`, `agentspec`, `open-agent-spec`, `pyagentspec`, `agentspecs` (PyPI JSON API, 2027-01-01)
- OpenAI Agents SDK README: https://cdn.jsdelivr.net/gh/openai/openai-agents-python@main/README.md (cache 2026-12-21)
- LangGraph application structure: https://docs.langchain.com/langgraph-platform/application-structure (cache 2026-10-28)
- CrewAI agents: https://docs.crewai.com/en/concepts/agents
- Google ADK Agent Config: https://adk.dev/agents/config/
- Microsoft Agent Framework Declarative Workflows 1.0: https://devblogs.microsoft.com/agent-framework/move-agent-orchestration-workflows-out-of-code-with-agent-framework-declarative-workflows-1-0/
- OpenTelemetry GenAI attribute registry: https://opentelemetry.io/docs/specs/semconv/registry/attributes/gen-ai/index.md
- LLM eval framework comparison matrix: https://aadhar-build.github.io/llm-evals-comparison/comparisons/full-matrix.html
- Dotprompt reference: https://google.github.io/dotprompt/reference
- Prompty repository: https://github.com/Microsoft/prompty/ (search result only, not opened)

### Not yet read, and worth a follow-up

- The full A2A v1.0 specification text (we used the AAIF guide).
- The OpenTelemetry `semantic-conventions-genai` repository (the raw file did not load).
- CrewAI's `tasks.yaml` and Process reference pages.
- The `skills-ref` validator source, to decide whether we call it or re-implement its checks.
