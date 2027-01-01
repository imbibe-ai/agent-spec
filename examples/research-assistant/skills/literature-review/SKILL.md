---
name: literature-review
description: Screens search results for relevance and recency, and extracts findings with citations. Use when asked to review or summarize research on a topic.
license: Apache-2.0
metadata:
  agentspec.requires-tools: "mcp:arxiv/search_papers mcp:arxiv/read_paper"
---

# Literature review

1. Search with two or three phrasings of the topic.
2. Keep papers from the last five years unless the user asks otherwise.
3. Read the abstract and conclusion of each candidate before keeping it.
4. Extract at most three findings per paper, each with a citation.
