# Oracle Agent Spec export and import

Oracle's [Open Agent Specification](https://oracle.github.io/agent-spec/) (Agent Spec) describes agents, tools and flows as JSON components that runtimes such as WayFlow load through the `pyagentspec` SDK. UAPS exports to it and imports from it, so a project can move to an Agent Spec runtime and Agent Spec components can start a UAPS project. The mapping is in SPECIFICATION.md §8.5.

```bash
uaps export oracle-agentspec            # or: uaps build --target oracle-agentspec
# build/oracle-agentspec/agents/<agent>.json, flows/<workflow>.json, EXPORT_REPORT.md, export-report.json
```

Load a file with Oracle's SDK:

```python
from pyagentspec import AgentSpecDeserializer
flow = AgentSpecDeserializer().from_json(open("build/oracle-agentspec/flows/research-pipeline.json").read())
```

Each export is checked in CI by loading every file with `pyagentspec` (26.3.1 at the time of writing). An agent that hands off becomes a `Swarm`; an A2A handoff or `remote-agent` step becomes an `A2AAgent`; tool approvals other than `never` become `requires_confirmation`. Model ids come from the first environment, or `--env`. API keys are never written: set them in the Agent Spec runtime.

## What Agent Spec cannot carry

`EXPORT_REPORT.md` lists each feature that has no Agent Spec field, with the component it belongs to. The usual ones:

- guardrails, limits and permissions, policies, memory, knowledge pipelines and skills;
- a step's `when`, `loop`, `onError` and timeout, and parallel steps (the flow runs them one after another);
- a `with` value that is more than one reference, such as `"left ${{ steps.a.output.text }}"`;
- human approve steps, which become input messages.

These are kept in each component's `metadata.uaps`, so nothing is lost on the way back, but an Agent Spec runtime does not apply them.

Agent Spec passes an agent's inputs through `{{placeholders}}` in the system prompt, while UAPS passes them as the user message. The export adds an `Input` list with a placeholder for each input the prompt does not already mention, and import removes it again.

## Import

```bash
uaps import oracle-agentspec build/oracle-agentspec --into ../copy      # a file or a folder
uaps import oracle-agentspec team.json --into new-project --name team
uaps validate --project new-project
```

With `metadata.uaps` (files that UAPS exported), import writes back the original agents, tools and workflows exactly; the round-trip tests compare them document by document. Without it, import maps Agent Spec fields: `Agent` and `Swarm` become agents with handoffs, LLM configs become model profiles in a new manifest, `MCPTool`s become MCP servers with `allowTools`, `RemoteTool`s become HTTP tools, and each `ServerTool` becomes a tool contract with a stub in `tools/<name>.py`, because Agent Spec does not carry the tool's code. Flows become workflows in control-flow order, with `with` and `output.from` taken from the data-flow edges. Import never overwrites a file that exists; an existing manifest is left as it was, and the model profiles and MCP servers to add are printed.
