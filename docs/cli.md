# CLI reference

`agent-spec` is installed with the package (`pip install -e .` from a checkout). Every command that works on a project finds it by looking for `agent-project.yaml` in the current folder and its parents, or takes `--project PATH`.

| Command | What it does |
|---|---|
| `agent-spec init NAME [--dir D] [--provider P] [--model M]` | New project: manifest, AGENTS.md, README, `.gitignore`, constitution, a first feature spec, an `assistant` agent and a `smoke` eval suite. Valid with no warnings. |
| `agent-spec add-agent NAME [--role TEXT] [--model model:ALIAS]` | `agents/NAME/agent.yaml` and `instructions.md`. |
| `agent-spec add-tool NAME [--side-effects none\|read\|write\|external] [--approval RULE] [--agent A]` | Native tool contract `tools/NAME.yaml` and a stub in `src/tools/`. `write` and `external` default to `approval: always`. `--agent` binds it. |
| `agent-spec add-skill NAME [--description TEXT] [--agent A]` | `skills/NAME/SKILL.md` in the Agent Skills format. `--agent` binds it. |
| `agent-spec add-workflow NAME [--agents a,b,c] [--approval]` | A workflow that runs the agents in order, each passing `answer` to the next as `message`, optionally with a human approval before the last. |
| `agent-spec add-eval NAME --target REF [--covers REQ-001,…]` | `evals/NAME/eval.yaml` and `datasets/cases.jsonl`. |
| `agent-spec new-spec "TITLE"` | `specs/NNN-slug/` with spec, clarify, plan, tasks and release templates and fresh requirement ids. |
| `agent-spec validate [PATH] [--format text\|json] [--strict] [-q]` | All validation passes. Exit code 1 on errors (or warnings with `--strict`), 2 when no project is found. |
| `agent-spec status` | Where each feature stands in the lifecycle, and which requirements no eval suite covers yet. |
| `agent-spec explain CODE` | What a diagnostic code means. |
| `agent-spec schema show KIND` / `schema export DIR` | Print one schema as JSON / write all schemas as `*.schema.json`. |
| `agent-spec --version` | Version. |

`add-*` commands never overwrite a file unless `--force` is given, and edits to existing agents keep their comments. After any of them, `agent-spec validate` still passes.

## In CI

```yaml
- run: pip install agent-spec   # once published; for now: pip install git+https://github.com/imbibe-ai/agent-spec
- run: agent-spec validate --strict
```

`--format json` prints `{ok, errors, warnings, diagnostics: [{code, severity, message, file, location}]}` for tools that annotate pull requests.
