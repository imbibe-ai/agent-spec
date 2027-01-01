---
description: "Check the UAPS project: schemas, references, permissions and portability to the build targets"
---

# UAPS: validate

## User Input

$ARGUMENTS

## Steps

1. Find the UAPS project: the folder with `agent-project.yaml` (the repository root unless the user names another with `--project`).
2. Run `uaps validate --format json` there. If the user named build targets, also run `uaps validate --target <target> -v` for each.
3. Report errors first, then warnings, each with its code, file and location. Codes are explained by `uaps explain <CODE>`.
4. For each error, propose the smallest fix in the UAPS documents (agents/, tools/, workflows/, evals/, policies/, agent-project.yaml) and apply it only if the user agrees.
5. Finish when `uaps validate --strict` passes, or list what is left and why.
