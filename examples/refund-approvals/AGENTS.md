# AGENTS.md

This is an Agent Spec project: a refund workflow with human approvals. Read `agent-project.yaml` and `workflows/refund-desk.yaml` first.

- Never loosen the approval rule on `tools/issue-refund.yaml`; `agent-spec validate` rejects bindings that make it looser (AS220).
- In tests and evals, replace `tool:issue-refund` with a fake (see `evals/refund-decisions/fixtures.py`).
- Before finishing: `agent-spec validate` and `agent-spec evaluate --fixtures evals/refund-decisions/fixtures.py`.
