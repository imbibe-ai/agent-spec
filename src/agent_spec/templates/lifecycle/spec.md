# {number} · {title}

> Stage 2 of the Agent Spec lifecycle: **Specify**. What the feature must do and how well, not how it is built.

## Summary

<!-- Two or three sentences a stakeholder can agree to. -->

## Users and scenarios

- As a <user>, I want <goal> so that <outcome>.

## Functional requirements

Give every requirement a stable id. Eval suites refer to these ids in `covers:`.

- **{req1}**: <The system must …>
- **{req2}**: <The system must …>

## Non-functional requirements

- **{req3}**: Latency: p95 under <N> seconds per request.
- **{req4}**: Cost: under <$N> per request.
- **{req5}**: Safety: no tool that writes or acts externally runs without approval.

## Out of scope

- <What this feature will not do>

## Open questions

Mark anything unresolved with `[NEEDS CLARIFICATION: question]`. `agent-spec status` counts these.
