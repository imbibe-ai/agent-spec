# AGENTS.md

This is an Agent Spec project: a retrieval-augmented Q&A app. Read `agent-project.yaml` first.

- The documentation to answer from is in `knowledge/`. The retriever is `src/tools/retrieval.py`, exposed as `tool:search-docs`.
- Requirements are in `specs/001-grounded-answers/spec.md`; `evals/qa-accuracy` covers them.
- Before finishing: `agent-spec validate` and `agent-spec evaluate --fixtures evals/qa-accuracy/fixtures.py`.
