# Conformance

A build target conforms when it passes the conformance suite in `uaps.conformance` (SPECIFICATION.md §11).

```bash
uaps conformance --target langgraph
```

The suite runs 32 scenarios against a bundled project (`src/uaps/conformance/project/`) with a scripted model, and checks output, tool calls, approvals asked, step statuses, handoffs and errors against expected values:

| Area | Scenarios |
|---|---|
| Agents | final answer, tool call, tool error returned to the model, invalid tool input, input defaults, invalid input, invalid output, skill loading, handoff, handoff to a remote A2A agent |
| Memory | long-term memory saves and recalls a fact |
| Approvals and limits | always (denied, approved), first-use asks once, maxToolCalls stops the run, token usage reaches the trace, maxTokensPerRun stops the run, deny by default |
| Guardrails | output redaction, input block |
| Workflows | sequential with state, parallel fan-out and join, conditional skip and run, loop, human approve, human reject (fail, skip dependents), human input, onError continue, sub-workflow, remote A2A agent step |

Current results (scripted model, on the versions in [portability.md](portability.md)):

| Target | Passed |
|---|---|
| reference | 32/32 |
| langgraph 1.3.6 | 32/32 |
| openai-agents 0.30.0 | 32/32 |
| crewai 1.15.56 | 32/32 |
| google-adk 2.17.1 | 32/32 |

A third-party target runs the same suite: `run_conformance(MyAdapter())` returns a report whose `failures()` names each failing scenario and what differed.
