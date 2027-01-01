# The UAPS lifecycle

UAPS projects move through eight stages. Stages 1–5 and 8 are Markdown files, laid out so GitHub Spec Kit users recognise them; stage 6 is the code and UAPS documents; stage 7 is `uaps evaluate`.

| # | Stage | File or command | Done when |
|---|---|---|---|
| 1 | Constitution | `specs/constitution.md` | Principles and the definition of done are written |
| 2 | Specify | `specs/NNN-feature/spec.md` | Requirements have ids (`REQ-001`) |
| 3 | Clarify | `specs/NNN-feature/clarify.md` | No `[NEEDS CLARIFICATION: …]` marker is left |
| 4 | Plan | `specs/NNN-feature/plan.md` | Components, models, tools, permissions and targets are named |
| 5 | Tasks | `specs/NNN-feature/tasks.md` | Tasks are listed as `- [ ]` checkboxes |
| 6 | Implement | `agents/`, `tools/`, `src/`, … | Every task is checked |
| 7 | Evaluate | `uaps evaluate` | Every requirement is in some suite's `covers:` and gating suites pass |
| 8 | Release | `specs/NNN-feature/release.md`, `uaps build` | Version and results are recorded |

`uaps init` writes the constitution and a first feature; `uaps new-spec "title"` starts another. `uaps status` reads the files and reports each feature's next stage:

```text
constitution: yes
001-literature-search: next stage implement | requirements 3 | open questions 0 | tasks 4/6 | covered by evals 3/3
```

## Traceability

Requirement ids connect the stages. `spec.md` defines them, eval suites list the ones they prove in `covers:`, the validator warns when a suite covers an id no spec defines (AS403), and `status` lists ids no suite covers yet.

## Working with coding agents

The `AGENTS.md` that `init` writes tells coding agents to follow the constitution, work from the current `tasks.md`, use `uaps add-*` to create components, and run `uaps validate` and `evaluate` before finishing. Any AGENTS.md-aware agent (Codex, Claude Code, Cursor, Copilot and others) picks it up without configuration.

## Using Spec Kit

### The UAPS extension

UAPS ships a Spec Kit extension that adds the two stages Spec Kit lacks, Evaluate and Release, as commands after `/speckit.implement`:

```bash
uaps speckit export uaps-ext                 # writes the extension
specify extension add --dev ./uaps-ext       # run in your Spec Kit project
```

| Command | What it does |
|---|---|
| `speckit.uaps.validate` | runs `uaps validate` and proposes fixes |
| `speckit.uaps.evaluate` | checks every requirement of the feature is covered by an eval suite, runs `uaps evaluate` and writes `evaluation.md` |
| `speckit.uaps.release` | builds the targets, reads the build reports and writes `release.md`; it never publishes or deploys |

An optional `after_implement` hook offers the evaluation right after implementation. Each agent integration names the commands its own way (for example `/speckit-uaps-evaluate` as a Claude Code or Copilot skill).

### Keeping the Spec Kit layout

Teams already on Spec Kit can keep its `.specify/` layout and point the manifest at it:

```yaml
spec:
  lifecycle:
    constitution: .specify/memory/constitution.md
    specs: specs
```
