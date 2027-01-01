# Refund approvals (human-in-the-loop workflow)

An Agent Spec example in which agents decide and people approve. A request goes through `workflows/refund-desk.yaml`:

```mermaid
flowchart LR
  T[triage<br/>agent + get-order] --> M{{manager-review<br/>human input, only if amount > limit}}
  P[policy<br/>tool step] --> M
  M --> R[refund<br/>issue-refund: external, approval always]
  T --> Y[reply<br/>agent]
  R --> Y
```

What it shows:

- **Parallel steps**: `triage` and `policy` start together; `manager-review` waits for both.
- **Conditions**: `manager-review` runs only for large eligible refunds; `refund` only for eligible ones that are small or approved.
- **Two kinds of human involvement**: a manager's decision as a human `input` step, and the operator's approval that `issue-refund` demands on every call because it is `sideEffects: external` with `approval: always`.
- **Error policies**: `triage` retries once; a failed payment does not stop the reply (`onError: continue`).
- **An HTTP tool** with a secret reference, replaced by a fake in the fixtures.

```bash
agent-spec validate
agent-spec evaluate --fixtures evals/refund-decisions/fixtures.py              # offline
agent-spec evaluate --fixtures evals/refund-decisions/fixtures.py -t langgraph # LangGraph: interrupt() for the manager
agent-spec build --target langgraph && cat build/langgraph/BUILD_REPORT.md     # effective approvals per tool
```

On LangGraph the workflow compiles to a `StateGraph`, and the manager step becomes an `interrupt()`. `agent-spec run` asks in the terminal, and `app.run(..., approvals=handler)` lets your own UI answer. On the other targets the same step calls your approval handler.
