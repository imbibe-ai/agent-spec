---
description: "Stage 7: run the eval suites and check every requirement of the feature is covered and passing"
---

# UAPS: evaluate

## User Input

$ARGUMENTS

## Goal

Prove the current feature works: every requirement id (`REQ-nnn`) in its `spec.md` is listed in some eval suite's `covers:`, and every gating suite passes on the project's build targets.

## Steps

1. Find the current feature folder under `specs/` (the one `/speckit.implement` just finished, or the one the user names) and read the requirement ids in its `spec.md`.
2. Run `uaps status` and note which of those requirements no eval suite covers yet.
3. For each uncovered requirement, add or extend an eval suite with `uaps add-eval <name> --target <agent:…|workflow:…> --covers REQ-nnn`, and write dataset cases in `evals/<name>/datasets/` that test exactly that requirement. Prefer deterministic metrics (`builtin/contains`, `builtin/json-schema`, `builtin/tool-called`) and use `builtin/llm-judge`, `ragas/…` or `promptfoo/…` only where judgement is needed.
4. Run `uaps validate --strict`, then `uaps evaluate --format markdown` for each target in the manifest's `targets` (add `--fixtures <file>` when the project keeps offline fixtures; ask the user before running against a paid model).
5. Fill `templates/evaluation-template.md` (the `uaps-evaluation` template) into `specs/<feature>/evaluation.md` with the results, the requirement coverage and any failing metric with its reason.
6. If a gating suite fails, do not weaken thresholds or delete cases. Report the failures and propose fixes to the agents, tools or workflows, then run the evaluation again.
