---
description: "Stage 8: build the targets and record the release with its evaluation results"
---

# UAPS: release

## User Input

$ARGUMENTS

## Steps

1. Confirm `specs/<feature>/evaluation.md` exists and every gating suite passed. If not, stop and run __SPECKIT_COMMAND_UAPS_EVALUATE__ first.
2. Run `uaps build --target <target>` for each target the user wants to ship (default: the manifest's `targets`). Read each `build/<target>/BUILD_REPORT.md` and list every feature marked emulated or not enforced.
3. Propose the new `metadata.version` for `agent-project.yaml` (SemVer: a breaking change to an agent's input or output schema is a major version) and apply it if the user agrees.
4. Fill `templates/release-template.md` (the `uaps-release` template) into `specs/<feature>/release.md`: version, targets, evaluation summary, changes and known limitations from the build reports.
5. Do not publish packages, push images or deploy. Tell the user the release record is ready and which commands they can run to ship it.
