# 001 · Literature search

## Requirements

- **REQ-001** Given a topic, return up to `maxPapers` relevant papers with title, citation and findings.
- **REQ-002** Every sentence in the summary carries a citation from the returned paper list.
- **REQ-003** If no relevant papers are found, say so and return an empty list.

## Non-functional

- p95 end-to-end latency under 60 s; cost under $0.25 per run.
