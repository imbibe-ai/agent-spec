# 001 · Grounded answers

## Functional requirements

- **REQ-001**: Given a question the documentation answers, the app returns an answer that contains the relevant command or fact.
- **REQ-002**: Every answer lists the source ids of the passages it used; the app always searches before answering.
- **REQ-003**: When the documentation does not answer the question, the app says "The documentation does not say." and cites nothing.

## Non-functional requirements

- **REQ-004**: p95 latency under 20 seconds and under $0.01 per question (budgets in the eval suite).
