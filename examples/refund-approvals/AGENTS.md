# AGENTS.md

This is an UAPS project: a refund workflow with human approvals. Read `agent-project.yaml` and `workflows/refund-desk.yaml` first.

- Never loosen the approval rule on `tools/issue-refund.yaml`; `uaps validate` rejects bindings that make it looser (AS220).
- In tests and evals, replace `tool:issue-refund` with a fake (see `evals/refund-decisions/fixtures.py`).
- Before finishing: `uaps validate` and `uaps evaluate --fixtures evals/refund-decisions/fixtures.py`.
