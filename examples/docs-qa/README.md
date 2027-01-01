# Docs Q&A (retrieval-augmented generation)

An Agent Spec example that answers questions about a fictional tool, Orbit CLI, from the Markdown files in `knowledge/`, citing the passages it used.

| Part | File |
|---|---|
| Agent | `agents/answerer/agent.yaml`: structured output `{answer, citations}`, input and output guardrails, read-only permissions |
| Retrieval | `tools/search-docs.yaml` + `src/tools/retrieval.py`: BM25 over paragraph chunks, no dependencies |
| Requirements | `specs/001-grounded-answers/spec.md` (REQ-001 to REQ-004) |
| Evaluation | `evals/qa-accuracy/`: key facts, retrieval before answering, groundedness by an LLM judge, latency and cost budgets |

```bash
agent-spec validate
agent-spec evaluate --fixtures evals/qa-accuracy/fixtures.py                # offline, scripted model
agent-spec evaluate --fixtures evals/qa-accuracy/fixtures.py -t crewai      # same script inside CrewAI
agent-spec build --target openai-agents
OPENAI_API_KEY=... DEFAULT_MODEL=... agent-spec run -t openai-agents -i '{"question": "How do I install Orbit?"}'
```

**Why a tool and not a Pipeline?** The `Pipeline` kind for RAG (sources, chunking, embeddings, index, retriever, reranker) is planned for v0.3. Until then, retrieval is a native tool with a typed contract, which every build target already supports. Replacing `retrieval.py` with a vector store or an MCP server changes nothing else in the project.
