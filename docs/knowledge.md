# Knowledge pipelines

A `Pipeline` tells UAPS which documents an agent can search and how. Each agent that lists it in `knowledge` gets a read-only tool, `search_<pipeline>`, on every target. The rules are in SPECIFICATION.md §8.2.

```yaml
# pipelines/handbook.yaml
apiVersion: uaps.imbibe.ai/v1alpha1
kind: Pipeline
metadata: { name: handbook }
spec:
  description: The team handbook. Use it for questions about how we work.   # the search tool's description
  sources:
    - { path: "knowledge/**/*.md" }                       # globs from the project root
    - { path: "data/faq.jsonl", format: jsonl, textField: answer }
  chunking: { strategy: paragraph, size: 800, overlap: 0 }   # or fixed windows of size characters
  index: { type: bm25 }                                      # or { type: embedding, model: model:embed }
  retrieval: { k: 4, minScore: 0.1 }
```

```yaml
# agents/helper/agent.yaml
spec:
  knowledge: [pipeline:handbook]
```

The model calls `search_handbook` with `{query, k}` and gets back up to `k` passages, best first, each with its `source` file, `chunk` number and `score`. Nothing needs installing for BM25. An `embedding` index calls an OpenAI-compatible `/embeddings` endpoint with the model profile you name (its `endpoint` and `apiKey`), and caches the vectors in `.uaps/index/<pipeline>.json` until a source file changes.

A pipeline can also rank long-term memory: with `memory.longTerm.store: pipeline:handbook`, `recall` orders saved facts with the pipeline's index type instead of word overlap.

The validator warns when a source matches no files (AS226) and reports an embedding index with no model as an error (AS227). In a build, the pipeline's files travel with the project folder, so keep them inside the project.
