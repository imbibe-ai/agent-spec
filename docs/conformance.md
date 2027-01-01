# Conformance

A build target conforms when it passes the conformance suite in `uaps.conformance` (SPECIFICATION.md §11).

```bash
uaps conformance --target langgraph
```

The suite runs 29 scenarios against a bundled project (`src/uaps/conformance/project/`) with a scripted model, and checks output, tool calls, approvals asked, step statuses, handoffs and errors against expected values:

| Area | Scenarios |
|---|---|
| Agents | final answer, tool call, tool error returned to the model, invalid tool input, input defaults, invalid input, invalid output, skill loading, handoff |
| Approvals and limits | always (denied, approved), first-use asks once, maxToolCalls stops the run, token usage reaches the trace, maxTokensPerRun stops the run, deny by default |
| Guardrails | output redaction, input block |
| Workflows | sequential with state, parallel fan-out and join, conditional skip and run, loop, human approve, human reject (fail, skip dependents), human input, onError continue, sub-workflow |

Current results (scripted model, on the versions in [portability.md](portability.md)):

| Target | Passed |
|---|---|
| reference | 29/29 |
| langgraph 1.3.6 | 29/29 |
| openai-agents 0.30.0 | 29/29 |
| crewai 1.15.56 | 29/29 |
| google-adk 2.17.1 | 29/29 |

A third-party target runs the same suite: `run_conformance(MyAdapter())` returns a report whose `failures()` names each failing scenario and what differed.
