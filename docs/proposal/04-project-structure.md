# 04 · Proposed universal project structure

> Status: **Phase 1 proposal for review.** A worked example lives in [`examples/research-assistant/`](../../examples/research-assistant/).

## Final proposal

```text
my-project/
├── agent-project.yaml        # kind: Project. The manifest. Only required Agent Spec file.
├── AGENTS.md                 # AGENTS.md standard, unchanged. Tells coding agents how to work here.
├── README.md
│
├── specs/                    # Lifecycle artifacts (Spec Kit compatible)
│   ├── constitution.md
│   └── 001-literature-search/
│       ├── spec.md           # requirements with stable ids (REQ-001 …)
│       ├── clarifications.md
│       ├── plan.md
│       └── tasks.md
│
├── agents/
│   └── researcher/
│       ├── agent.yaml        # kind: Agent
│       └── instructions.md   # system instructions (or a prompt reference)
│
├── skills/
│   └── literature-review/    # Agent Skills standard, unchanged
│       ├── SKILL.md
│       ├── scripts/
│       └── references/
│
├── tools/
│   ├── mcp-servers.yaml      # MCP servers this app connects to
│   └── citation-formatter.yaml   # kind: Tool (native tool contract)
│
├── workflows/
│   └── research-pipeline.yaml    # kind: Workflow
│
├── prompts/                  # Dotprompt, Prompty or plain Markdown
│   └── summarize.prompt
│
├── pipelines/                # kind: Pipeline (RAG and other LLM-app pipelines)
│   └── papers-index.yaml
│
├── evals/
│   └── research-quality/
│       ├── eval.yaml         # kind: EvalSuite
│       └── datasets/
│           └── golden.jsonl
│
├── policies/
│   └── default.yaml          # kind: Policy (permissions, approvals, egress)
│
├── deployment/
│   ├── local.yaml            # kind: Deployment
│   └── docker.yaml
│
├── src/                      # Code: native tool implementations, custom logic
├── tests/                    # Code tests (pytest)
└── build/                    # Generated per target by `agent-spec build`. Git-ignored.
    ├── langgraph/
    └── openai-agents/
```

## Changes from the brief's initial proposal, and why

| Brief | Proposal | Reason |
|---|---|---|
| `constitution.md` at root | `specs/constitution.md` (path configurable) | Keeps lifecycle files together. Spec Kit keeps it under `.specify/memory/`; the manifest's `lifecycle.constitution` field can point there for Spec Kit users. |
| `models/` folder | `models:` section in the manifest | A model profile is a few lines. A folder of one-line files adds navigation without adding information. Aliases (`model:default`, `model:fast`) let agents stay provider-neutral. |
| `memory/` folder | `memory:` block inside each agent | Memory is configuration of an agent (type, scope, retention), not a separate component. Persistent stores are declared as pipeline or deployment resources. |
| `adapters/` folder | Removed; adapters are SDK plugins, output goes to `build/<target>/` | Adapters are reusable code, not per-project content. Generated code should be reproducible and git-ignored. |
| `evaluations/` | `evals/` | Shorter; matches common usage (OpenAI Evals, promptfoo). Either name is fine; this is a style call. |
| — | `pipelines/` added | Section H (RAG, embeddings, retrieval, reranking) needs a home that is not an agent. |
| — | `src/` added | Native tools need implementation code somewhere predictable. |
| `tests/` | kept for code tests only | Behavioral quality checks belong in `evals/`; unit tests of tool code stay in `tests/`. |

## Rules

1. **Only `agent-project.yaml` is required.** A single-agent app can be one manifest plus one `agents/<name>/agent.yaml`.
2. **Discovery is by `kind`, not by folder.** Folders above are the default and what `init` generates; the manifest's `paths:` block can override them. The loader reads every `*.yaml` under the declared paths and indexes documents by `kind` and `metadata.name`.
3. **One component per file**, except `tools/mcp-servers.yaml`, which lists servers.
4. **Names** follow Agent Skills rules everywhere (lowercase `a-z0-9`, single hyphens, 1–64 characters, folder name matches `metadata.name`), so one naming rule covers the whole project.
5. **Reused standards keep their own files.** `SKILL.md`, `AGENTS.md`, `.prompt`/`.prompty` files are never wrapped or rewritten.
6. **Generated files go to `build/`** and are never hand-edited.
