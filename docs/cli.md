# CLI reference

`uaps` is installed with the package: `uv tool install git+https://github.com/imbibe-ai/uaps`, `uv sync` in a checkout, or `pip install -e .`. Every command that works on a project finds it by looking for `agent-project.yaml` in the current folder and its parents, or takes `--project PATH`.

| Command | What it does |
|---|---|
| `uaps init NAME [--dir D] [--provider P] [--model M]` | New project: manifest, AGENTS.md, README, `.gitignore`, constitution, a first feature spec, an `assistant` agent and a `smoke` eval suite. Valid with no warnings. |
| `uaps add-agent NAME [--role TEXT] [--model model:ALIAS]` | `agents/NAME/agent.yaml` and `instructions.md`. |
| `uaps add-tool NAME [--side-effects none\|read\|write\|external] [--approval RULE] [--agent A]` | Native tool contract `tools/NAME.yaml` and a stub in `src/tools/`. `write` and `external` default to `approval: always`. `--agent` binds it. |
| `uaps add-skill NAME [--description TEXT] [--agent A]` | `skills/NAME/SKILL.md` in the Agent Skills format. `--agent` binds it. |
| `uaps add-workflow NAME [--agents a,b,c] [--approval]` | A workflow that runs the agents in order, each passing `answer` to the next as `message`, optionally with a human approval before the last. |
| `uaps add-eval NAME --target REF [--covers REQ-001,…]` | `evals/NAME/eval.yaml` and `datasets/cases.jsonl`. |
| `uaps add-policy NAME [--agent A] [--all]` | `policies/NAME.yaml` with starter rules, applied to one agent or (`--all`) every agent. See [policies.md](policies.md). |
| `uaps speckit export [DIR]` | Write the UAPS extension for GitHub Spec Kit (Evaluate and Release commands). See [lifecycle.md](lifecycle.md#using-spec-kit). |
| `uaps new-spec "TITLE"` | `specs/NNN-slug/` with spec, clarify, plan, tasks and release templates and fresh requirement ids. |
| `uaps validate [PATH] [--format text\|json] [--strict] [-q]` | All validation passes. Exit code 1 on errors (or warnings with `--strict`), 2 when no project is found. |
| `uaps status` | Where each feature stands in the lifecycle, and which requirements no eval suite covers yet. |
| `uaps explain CODE` | What a diagnostic code means. |
| `uaps targets` / `uaps portability` | Build targets and whether their framework is installed / the feature support matrix. |
| `uaps build --target T [--out D]` | A runnable build for one framework (`app.py`, Dockerfile, build report, Agent Cards). `--target oracle-agentspec` writes an Agent Spec export instead. See [portability.md](portability.md). |
| `uaps run [REF] --target T --input JSON [--env E] [--yes]` | Run an agent or workflow on a framework with real models. |
| `uaps evaluate [SUITE] --target T` | Run eval suites. See [evaluation.md](evaluation.md). |
| `uaps conformance --target T` | The conformance suite. See [conformance.md](conformance.md). |
| `uaps serve --target T [--host H] [--port P] [--env E] [--public-url URL] [--yes]` | Serve the project over HTTP and A2A (`/healthz`, `/run`, Agent Cards, `/a2a/<agent>`). Approvals are denied unless `--yes`. See [serving.md](serving.md). |
| `uaps a2a card AGENT [--url URL]` | Print an agent's A2A Agent Card. |
| `uaps deploy render NAME [--out D]` | Build a `Deployment`'s target and write `docker-compose.yaml` and `kubernetes.yaml`. See [serving.md](serving.md#deployments). |
| `uaps export oracle-agentspec [--out D] [--env E]` | Oracle Open Agent Specification JSON, with a report of what it cannot carry. See [oracle-agentspec.md](oracle-agentspec.md). |
| `uaps import oracle-agentspec FILE_OR_DIR [--into D] [--name N]` | Agent Spec Agents, Swarms and Flows as UAPS documents. |
| `uaps schema show KIND` / `schema export DIR` | Print one schema as JSON / write all schemas as `*.schema.json`. |
| `uaps --version` | Version. |

`add-*` commands never overwrite a file unless `--force` is given, and edits to existing agents keep their comments. After any of them, `uaps validate` still passes.

## In CI

```yaml
- uses: astral-sh/setup-uv@v6
- run: uvx --from git+https://github.com/imbibe-ai/uaps uaps validate --strict   # `uvx uaps` once published
```

Or with pip:

```yaml
- run: pip install git+https://github.com/imbibe-ai/uaps   # `pip install uaps` once published
- run: uaps validate --strict
```

`--format json` prints `{ok, errors, warnings, diagnostics: [{code, severity, message, file, location}]}` for tools that annotate pull requests.
