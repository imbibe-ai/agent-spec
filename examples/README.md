# Examples

Each example is a complete Agent Spec project: manifest, AGENTS.md, constitution and feature spec with requirement ids, agents, tools with code, workflows, and an eval suite with offline fixtures. CI validates each one, builds it for every target it lists, and runs its evals on every framework.

| Example | Shows |
|---|---|
| [research-assistant](research-assistant/) | MCP tools with declared side effects, a skill, a handoff, a human approval step, guardrails, an LLM judge and a regression baseline |
| [docs-qa](docs-qa/) | Retrieval-augmented answers with citations: a read-only retrieval tool, structured output, groundedness and cost budgets |
| [refund-approvals](refund-approvals/) | Human-in-the-loop money movement: parallel steps, conditions, a manager's decision as a human input step, an external HTTP tool that always needs approval, error policies |

Try any of them offline:

```bash
cd examples/docs-qa
agent-spec validate
agent-spec evaluate --fixtures evals/qa-accuracy/fixtures.py
agent-spec evaluate --fixtures evals/qa-accuracy/fixtures.py --target langgraph   # after pip install -e ".[langgraph]"
```

With real models, set the environment variables the manifest names (for example `DEFAULT_MODEL` and `OPENAI_API_KEY`) and run `agent-spec run --target <t>` or `agent-spec evaluate --target <t>` without `--fixtures`.
