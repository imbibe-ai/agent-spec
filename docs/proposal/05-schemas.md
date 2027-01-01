# 05 · Initial schemas (v1alpha1 draft)

> Status: **Phase 1 draft for review.** Schemas are JSON Schema 2020-12 written in YAML, in [`schemas/v1alpha1/`](../../schemas/v1alpha1/). The worked example in [`examples/research-assistant/`](../../examples/research-assistant/) validates against them (`python scripts/validate_examples.py`, `pytest tests/`).

## What is in this draft

| Kind | Schema | Example |
|---|---|---|
| Shared definitions | [`common.schema.yaml`](../../schemas/v1alpha1/common.schema.yaml) | — |
| `Project` | [`project.schema.yaml`](../../schemas/v1alpha1/project.schema.yaml) | [`agent-project.yaml`](../../examples/research-assistant/agent-project.yaml) |
| `Agent` | [`agent.schema.yaml`](../../schemas/v1alpha1/agent.schema.yaml) | [`agents/researcher/agent.yaml`](../../examples/research-assistant/agents/researcher/agent.yaml) |
| Skill (Agent Skills, mirrored) | [`skill-frontmatter.schema.yaml`](../../schemas/v1alpha1/skill-frontmatter.schema.yaml) | [`skills/literature-review/SKILL.md`](../../examples/research-assistant/skills/literature-review/SKILL.md) |
| `Tool` | [`tool.schema.yaml`](../../schemas/v1alpha1/tool.schema.yaml) | [`tools/citation-formatter.yaml`](../../examples/research-assistant/tools/citation-formatter.yaml) |
| `Workflow` | [`workflow.schema.yaml`](../../schemas/v1alpha1/workflow.schema.yaml) | [`workflows/research-pipeline.yaml`](../../examples/research-assistant/workflows/research-pipeline.yaml) |
| `EvalSuite` | [`eval-suite.schema.yaml`](../../schemas/v1alpha1/eval-suite.schema.yaml) | [`evals/research-quality/eval.yaml`](../../examples/research-assistant/evals/research-quality/eval.yaml) |

`Tool` was added beyond the brief's five because agents need something concrete to reference. `Policy`, `Pipeline` (RAG) and `Deployment` are designed in [03-architecture.md](03-architecture.md) but their schemas wait for Phase 3; for now an agent's permissions live inline under `spec.permissions`.

## Design choices, briefly

- **One envelope** (`apiVersion`, `kind`, `metadata`, `spec`) for every kind, so one loader handles all files and every file states its spec version.
- **One naming rule** everywhere, copied from Agent Skills.
- **Typed string references** (`agent:`, `tool:`, `mcp:<server>/<tool>`, `skill:`, `workflow:`, `prompt:`, `model:`, `pipeline:`, `REQ-nnn`, `secret:`). JSON Schema checks their shape; the Phase 4 validator checks that they resolve.
- **Skills are not redefined.** The skill schema mirrors agentskills.io and is no stricter than it. Pins (`git` + full `commit`, optional `sha256`) live in the manifest.
- **Security in the schema, not only in docs:** tools must declare `sideEffects`; `write` and `external` tools must declare `approval`; secrets must be `secret:NAME` references; remote skills must be pinned to a commit; MCP servers expose no tools unless listed in `allowTools`.
- **Workflows are a DAG** through `needs` (parallel by default when dependencies allow), with `when` for conditions, `loop` for bounded repetition, `human` steps for approval, and `remote-agent` steps for A2A agents.
- **Evals declare, runners compute.** Metrics are `<runner>/<metric>`; each has a `category` matching the brief's list (correctness, grounding, hallucination, safety, robustness, latency, cost, tool-use); `covers` links a suite to requirement ids for traceability.

## Open questions for review

1. **Expression language** for `${{ … }}` in workflows: CEL (typed, sandboxed, widely implemented), JMESPath, or a minimal path-only syntax for v1.
2. **Extension keys**: `x-<target>` everywhere, or a single `extensions:` map per document.
3. **Model ids in files**: this draft encourages `${ENV_VAR}` for model ids so files stay vendor-neutral; is that too indirect for small projects?
4. **`evals/` vs `evaluations/`** folder name.
5. **Approval override direction**: the agent can only make a tool's approval stricter. Enforced in Phase 4 (cross-reference pass), not expressible in JSON Schema.
