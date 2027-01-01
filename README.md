<p align="center">
  <img src="docs/assets/banner.png" alt="Imbibe AI, A Data Glacier Company. Universal Agent Project Spec (UAPS): Universal Specification for Agentic AI Development. Define Once. Build Consistently. Execute Anywhere." width="100%">
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: Apache 2.0" src="https://img.shields.io/badge/license-Apache%202.0-D47A2A?style=flat-square&labelColor=2B0B00"></a>
  <img alt="Status: pre-alpha" src="https://img.shields.io/badge/status-pre--alpha-8B5CF6?style=flat-square&labelColor=2B0B00">
  <img alt="Spec: v1alpha1" src="https://img.shields.io/badge/spec-v1alpha1-0066FF?style=flat-square&labelColor=2B0B00">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-00D4FF?style=flat-square&labelColor=2B0B00">
</p>

<p align="center"><b>Imbibe AI</b> · An open-source initiative</p>

---

**Universal Agent Project Spec (UAPS)** is an open, framework-neutral specification and toolkit for building LLM and agentic AI applications the same way every time: one project manifest, typed agent, tool, workflow and evaluation files, and builds to the runtime you already use.

It is **not** another agent runtime. It composes the open standards that already exist and adds only what none of them cover.

> **Status: pre-alpha.** The `v1alpha1` specification, schemas, Python SDK, validator, CLI and build targets for LangGraph, the OpenAI Agents SDK, CrewAI and Google ADK, the evaluation runner, the conformance suite and three end-to-end examples are here. Nothing is published to PyPI yet; see the [roadmap](ROADMAP.md).

## Why

Agent projects today are spread across a coding-agent file (AGENTS.md), skills (Agent Skills), tool servers (MCP), framework code (LangGraph, OpenAI Agents SDK, CrewAI, Google ADK) and whichever eval tool the team picked. Each piece validates itself. Nothing says *this app is these agents, skills, tools, prompts, models, evals and policies*, and checks that they fit together.

UAPS fills that gap:

| UAPS adds | UAPS reuses, unchanged |
|---|---|
| A project manifest (`agent-project.yaml`) | [AGENTS.md](https://agents.md/) for coding-agent context |
| Cross-reference validation across all files | [Agent Skills](https://agentskills.io/specification) for skills |
| A declarative permission and approval model | [MCP](https://modelcontextprotocol.io/) for tools |
| Tool-neutral eval suites linked to requirements | [A2A](https://aaif.io/) Agent Cards for agent discovery |
| A portable core with declared per-framework loss | [OpenTelemetry GenAI](https://opentelemetry.io/docs/specs/semconv/registry/attributes/gen-ai/) for traces and eval results |
| Evaluate and Release stages for the lifecycle | [GitHub Spec Kit](https://github.com/github/spec-kit) for constitution → specify → plan → tasks → implement |

> **A note on the name.** This project was called "Agent Spec" during its first phases. It is now **Universal Agent Project Spec (UAPS)**, because Oracle already publishes the [Open Agent Specification](https://github.com/oracle/agent-spec), also called "Agent Spec", which defines portable agents and flows. UAPS is a different, project-level layer; we plan to **export to** Oracle's format rather than compete with it.

## How it fits together

```mermaid
flowchart LR
  subgraph Project["Your project"]
    M[agent-project.yaml]
    A[agents/*.yaml]
    S[skills/*/SKILL.md]
    T[tools/*.yaml + MCP servers]
    W[workflows/*.yaml]
    E[evals/*/eval.yaml]
  end
  M --> V{{uaps validate}}
  A & S & T & W & E --> V
  V --> EV{{uaps evaluate}}
  V --> B{{uaps build --target}}
  B --> LG[LangGraph]
  B --> OA[OpenAI Agents SDK]
  B --> CR[CrewAI]
  B --> ADK[Google ADK]
  EV --> OT[(OpenTelemetry)]
```

## Project layout

```text
my-project/
├── agent-project.yaml     # the one required file
├── AGENTS.md              # AGENTS.md standard
├── specs/                 # constitution, requirements (REQ-001 …), plans, tasks
├── agents/<name>/agent.yaml
├── skills/<name>/SKILL.md # Agent Skills standard
├── tools/                 # native tool contracts + mcp-servers.yaml
├── workflows/
├── prompts/               # Dotprompt, Prompty or Markdown
├── pipelines/             # RAG and other LLM-app pipelines
├── evals/<suite>/eval.yaml + datasets/
├── policies/  deployment/  src/  tests/
└── build/                 # generated per target, git-ignored
```

Why each folder is there, and what changed from the first proposal: [docs/proposal/04-project-structure.md](docs/proposal/04-project-structure.md).

## A taste of the format

```yaml
apiVersion: uaps.imbibe.ai/v1alpha1
kind: Agent
metadata:
  name: researcher
  version: 0.1.0
spec:
  role: Find relevant recent papers on a topic and extract their key findings.
  instructions: { file: instructions.md }
  model: model:default
  tools:
    - mcp:arxiv/search_papers
    - tool:citation-formatter
  skills: [skill:literature-review]
  handoffs: [agent:writer]
  permissions:
    network: { allow: [] }
    requireApprovalFor: [write, external]
```

Three complete examples are in [`examples/`](examples/): a research assistant, a RAG Q&A app and a human-approval refund workflow. New here? Start with [docs/getting-started.md](docs/getting-started.md).

## Install

UAPS isn't on PyPI yet, so install it from GitHub. [uv](https://docs.astral.sh/uv/) is the quickest way:

```bash
uv tool install git+https://github.com/imbibe-ai/uaps        # the uaps CLI, on your PATH
uvx --from git+https://github.com/imbibe-ai/uaps uaps --help  # or run it once without installing
uv add "uaps[langgraph] @ git+https://github.com/imbibe-ai/uaps"   # or add it to your own uv project
```

With pip:

```bash
pip install "uaps[langgraph] @ git+https://github.com/imbibe-ai/uaps"
```

Pick the extras you need: `langgraph`, `openai-agents`, `crewai`, `google-adk` and `mcp`. CrewAI and the OpenAI Agents SDK need different versions of `openai`, so install them in separate environments. Once UAPS is published, `uv add uaps` and `pip install uaps` will work too.

## Quick start

```bash
uaps init my-app && cd my-app
uaps add-agent researcher --role "Find recent papers on a topic."
uaps add-tool web-search --side-effects read --agent researcher
uaps add-skill literature-review --agent researcher
uaps add-workflow research --agents researcher,assistant --approval
uaps validate
uaps status

uv add "uaps[langgraph] @ git+https://github.com/imbibe-ai/uaps"   # or openai-agents, crewai, google-adk
uaps build --target langgraph      # writes build/langgraph/ and a build report
uaps run --target langgraph --input '{"message": "hi"}'
uaps evaluate -t langgraph         # run the eval suites
uaps conformance -t langgraph      # check the target against the spec
```

How each framework supports each feature, and what cannot be translated, is in [docs/portability.md](docs/portability.md). Evaluation is described in [docs/evaluation.md](docs/evaluation.md) and target conformance in [docs/conformance.md](docs/conformance.md); to check a project against a real model, see [docs/live-runs.md](docs/live-runs.md). Serving a project over HTTP and A2A, and Docker and Kubernetes deployments, are in [docs/serving.md](docs/serving.md); the Oracle Agent Spec export is in [docs/oracle-agentspec.md](docs/oracle-agentspec.md).

Every rule the validator applies has a stable code, listed in [SPECIFICATION.md](SPECIFICATION.md#9-validation-rules). The full command list is in [docs/cli.md](docs/cli.md), and the Constitution → Release stages in [docs/lifecycle.md](docs/lifecycle.md).

From Python:

```python
import uaps

report = uaps.validate("examples/research-assistant")
print(report.ok, [d.code for d in report.diagnostics])   # True ['AS404']

bundle = uaps.load_project("examples/research-assistant")
print(bundle.agents["researcher"].doc.spec.role)
```

## Documents

| Document | What it covers |
|---|---|
| [VISION.md](VISION.md) | Why UAPS exists and what it will not become |
| [SPECIFICATION.md](SPECIFICATION.md) | The normative v1alpha1 specification |
| [ARCHITECTURE.md](ARCHITECTURE.md) | How the reference implementation is built |
| [ROADMAP.md](ROADMAP.md) | MVP scope and phases |
| [docs/getting-started.md](docs/getting-started.md) | A ten-minute walkthrough |
| [docs/portability.md](docs/portability.md) · [docs/evaluation.md](docs/evaluation.md) · [docs/conformance.md](docs/conformance.md) · [docs/adapters.md](docs/adapters.md) · [docs/cli.md](docs/cli.md) · [docs/lifecycle.md](docs/lifecycle.md) · [docs/policies.md](docs/policies.md) · [docs/knowledge.md](docs/knowledge.md) · [docs/serving.md](docs/serving.md) · [docs/oracle-agentspec.md](docs/oracle-agentspec.md) · [docs/live-runs.md](docs/live-runs.md) | Guides |
| [CONTRIBUTING.md](CONTRIBUTING.md) · [GOVERNANCE.md](GOVERNANCE.md) · [SECURITY.md](SECURITY.md) · [CHANGELOG.md](CHANGELOG.md) | Working on the project |

## Phase 1 research

1. [Competitive analysis](docs/research/01-competitive-analysis.md): what each existing standard and framework covers, with sources
2. [Gap analysis](docs/research/02-gap-analysis.md): what is missing, and what UAPS should not do
3. [Architecture and specification boundaries](docs/proposal/03-architecture.md)
4. [Universal project structure](docs/proposal/04-project-structure.md)
5. [Initial schemas](docs/proposal/05-schemas.md): Project, Agent, Skill, Tool, Workflow, EvalSuite
6. [Roadmap and MVP scope](ROADMAP.md)

## Principles

Prefer existing standards · vendor and framework neutrality · security by default, with explicit permissions · human-readable YAML, machine-readable JSON Schema · reproducible builds · fail loudly instead of dropping features silently · community governance.

## Contributing

Feedback on the specification is the most useful contribution right now. See [CONTRIBUTING.md](CONTRIBUTING.md); security reports go through [SECURITY.md](SECURITY.md).

## License

[Apache License 2.0](LICENSE).

---

<p align="center"><sub><b>Imbibe AI</b> · A Data Glacier Company · Define Once. Build Consistently. Execute Anywhere.</sub></p>
