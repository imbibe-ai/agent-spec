# {project_title} constitution

> Stage 1 of the Agent Spec lifecycle: **Constitution**. The principles every spec, plan and change in this project follows. Change it rarely and on purpose.

## Purpose

<!-- One paragraph: who this application serves and what it must never do. -->

## Principles

1. **Safety first.** Every tool declares its side effects. Anything that writes or acts outside the app needs a human approval rule.
2. **Grounded output.** Answers cite their sources; the app says "I don't know" rather than guess.
3. **Measured quality.** Every requirement is covered by an eval suite before release (`covers: [REQ-…]`).
4. **Portable by default.** Use only the Agent Spec portable core unless a requirement needs a target-specific `x-` extension, and record why.
5. **Secrets stay out of files.** Use `secret:NAME` references and per-environment variables.

## Engineering standards

- `agent-spec validate` passes with no errors on every commit.
- `agent-spec evaluate` passes every gating suite before release.
- Model ids are set per environment, not hard-coded in agent files.

## Definition of done

- [ ] Spec, clarifications, plan and tasks are written and reviewed.
- [ ] All tasks are checked off.
- [ ] Eval suites cover every requirement and pass.
- [ ] Release notes are written.
