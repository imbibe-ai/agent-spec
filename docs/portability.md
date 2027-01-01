# Portability matrix

How each build target supports each portable feature. Generated from the adapters' own support tables with `uaps portability --markdown`; a test keeps this page in step with the code.

- **native**: the framework's own mechanism.
- **emulated**: the UAPS runtime provides the behaviour around or inside the framework, with the same semantics on every target.
- **not enforced**: the target cannot enforce it; the build report lists every use so a reviewer can see it.
- **no**: `uaps build` fails with AS700 if the project uses it.

Every target runs agents in its own framework. Approvals, call limits, guardrails, skills and input/output contracts go through one shared tool and agent layer so they behave the same everywhere; the conformance suite checks that.

| Feature | LangGraph | OpenAI Agents SDK | CrewAI | Google ADK |
|---|---|---|---|---|
| `agent.instructions` System instructions, role, goal and responsibilities | native | native | native | native |
| `agent.model` Model profile by alias with per-environment ids | native | native | native | native |
| `agent.tools.native` Native tools (tools/*.yaml, Python functions) | native | native | native | native |
| `agent.tools.mcp` MCP tools from servers in the manifest | native | native | native | native |
| `agent.structured-output` Output validated against the agent's output schema | emulated | native | emulated | emulated |
| `agent.handoffs` Handing the conversation to another agent | emulated | native | emulated | native |
| `agent.skills` Agent Skills (SKILL.md) with progressive disclosure | emulated | emulated | emulated | emulated |
| `agent.guardrails` Input and output guardrails | emulated | emulated | emulated | emulated |
| `agent.memory.long-term` Long-term memory stores | emulated | emulated | emulated | emulated |
| `agent.knowledge` Retrieval pipelines (knowledge) | emulated | emulated | emulated | emulated |
| `agent.a2a-handoff` Handoffs to remote A2A agents | emulated | emulated | emulated | emulated |
| `agent.a2a-expose` Publishing the agent over A2A | emulated | emulated | emulated | emulated |
| `agent.strategy.plan-and-execute` The plan-and-execute strategy hint | emulated | emulated | emulated | emulated |
| `tool.approval` Human approval before tool calls (effective rules, SPECIFICATION.md §5.2) | emulated | emulated | emulated | emulated |
| `tool.http` Native tools implemented as HTTP calls | emulated | emulated | emulated | emulated |
| `limits.max-tool-calls` permissions.limits.maxToolCalls | emulated | emulated | emulated | emulated |
| `limits.timeout` permissions.limits.timeoutSeconds | emulated | emulated | emulated | emulated |
| `limits.max-tokens` permissions.limits.maxTokensPerRun | emulated | emulated | emulated | emulated |
| `permissions.network` permissions.network.allow | not enforced | not enforced | not enforced | not enforced |
| `permissions.filesystem` permissions.filesystem read/write scopes | not enforced | not enforced | not enforced | not enforced |
| `workflow.sequential` Steps ordered by needs | native | emulated | native | native |
| `workflow.parallel` Steps whose needs are met run in parallel | native | emulated | native | native |
| `workflow.conditional` Steps with when | emulated | emulated | emulated | emulated |
| `workflow.loop` Steps with loop | emulated | emulated | emulated | emulated |
| `workflow.human` Human approval and input steps | native | emulated | emulated | emulated |
| `workflow.subworkflow` Steps that run another workflow | native | emulated | native | native |
| `workflow.tool-step` Steps that call a tool directly | native | emulated | emulated | emulated |
| `workflow.remote-agent` Steps that call a remote A2A agent | emulated | emulated | emulated | emulated |
| `workflow.error-policy` onError retry and continue | emulated | emulated | emulated | emulated |

### LangGraph

- `agent.a2a-handoff`: a transfer_to_remote_<host> tool that sends the task to the remote agent with the UAPS A2A client (JSON-RPC, A2A 1.0 or 0.3)
- `agent.a2a-expose`: uaps serve publishes the agent's Agent Card and answers A2A SendMessage requests
- `workflow.remote-agent`: the step calls the remote agent with the UAPS A2A client
- `agent.knowledge`: a search_<pipeline> tool per pipeline, backed by the UAPS retrieval runtime (BM25 or embeddings)
- `agent.memory.long-term`: remember and recall tools backed by the UAPS memory store (a JSON Lines file per scope under .uaps/memory by default)
- `agent.structured-output`: the agent is asked for JSON in its final message and the runtime validates it; response_format is not used because it costs a second model call
- `agent.handoffs`: a transfer_to_<agent> tool with return_direct runs the target agent and returns its answer
- `agent.tools.mcp`: called through the UAPS MCP client (not langchain-mcp-adapters) and wrapped as StructuredTool
- `agent.skills`: skill names and descriptions are added to the prompt; a load_skill tool returns SKILL.md bodies
- `agent.guardrails`: built-in guardrails run in the UAPS runtime around the agent
- `tool.approval`: the UAPS tool wrapper asks for approval before the call
- `limits.max-tool-calls`: counted by the tool wrapper; recursion_limit is also set
- `limits.max-tokens`: each model call's usage_metadata is recorded by a callback and the run stops once maxTokensPerRun is passed
- `permissions.network`: HTTP tools from tools/*.yaml are refused unless their host is allowed; Python tools and LangGraph itself are not sandboxed
- `permissions.filesystem`: LangGraph has no filesystem sandbox
- `agent.strategy.plan-and-execute`: treated as tool-loop
- `workflow.conditional`: evaluated inside the step's node; a skipped node still runs and records status skipped, so joins behave the same
- `workflow.loop`: repeated inside the step's node
- `workflow.error-policy`: retry and continue are handled inside the step's node
- `workflow.human`: interrupt() with an in-memory checkpointer; run() answers each interrupt with your approval handler and resumes

### OpenAI Agents SDK

- `agent.a2a-handoff`: a transfer_to_remote_<host> tool that sends the task to the remote agent with the UAPS A2A client (JSON-RPC, A2A 1.0 or 0.3)
- `agent.a2a-expose`: uaps serve publishes the agent's Agent Card and answers A2A SendMessage requests
- `workflow.remote-agent`: the step calls the remote agent with the UAPS A2A client
- `agent.knowledge`: a search_<pipeline> tool per pipeline, backed by the UAPS retrieval runtime (BM25 or embeddings)
- `agent.memory.long-term`: remember and recall tools backed by the UAPS memory store (a JSON Lines file per scope under .uaps/memory by default)
- `agent.tools.mcp`: MCP tools are called through the UAPS MCP client and exposed as FunctionTools, so approvals and limits apply the same way as on other targets
- `agent.skills`: skill names and descriptions are added to the instructions; a load_skill function tool returns SKILL.md bodies
- `agent.guardrails`: built-in guardrails run in the UAPS runtime around Runner.run, not as SDK guardrails
- `tool.approval`: the UAPS tool wrapper asks for approval before the call; the SDK's needs_approval (which pauses the run) is not used
- `limits.max-tool-calls`: counted by the tool wrapper; max_turns is also set to maxToolCalls + 2
- `limits.max-tokens`: each model call's usage is recorded in RunHooks.on_llm_end and the run stops once maxTokensPerRun is passed
- `permissions.network`: HTTP tools from tools/*.yaml are refused unless their host is allowed; Python tools and the SDK itself are not sandboxed
- `permissions.filesystem`: the SDK has no filesystem sandbox
- `agent.strategy.plan-and-execute`: treated as tool-loop
- `workflow.sequential`: workflows run in the UAPS reference runtime; each agent step is one Runner.run
- `workflow.human`: human steps call the approval handler you pass to run()

### CrewAI

- `agent.a2a-handoff`: a transfer_to_remote_<host> tool that sends the task to the remote agent with the UAPS A2A client (JSON-RPC, A2A 1.0 or 0.3)
- `agent.a2a-expose`: uaps serve publishes the agent's Agent Card and answers A2A SendMessage requests
- `workflow.remote-agent`: the step calls the remote agent with the UAPS A2A client
- `agent.knowledge`: a search_<pipeline> tool per pipeline, backed by the UAPS retrieval runtime (BM25 or embeddings)
- `agent.memory.long-term`: remember and recall tools backed by the UAPS memory store (a JSON Lines file per scope under .uaps/memory by default)
- `agent.instructions`: the role is CrewAI's role, the goal (or role) its goal, and the instructions its backstory
- `agent.structured-output`: the task asks for JSON matching the output schema and the runtime validates it; output_pydantic is not used because it needs a Python model
- `agent.handoffs`: emulated as a transfer_to_<agent> tool with result_as_answer; CrewAI delegation (allow_delegation) needs every agent in one crew
- `agent.tools.mcp`: called through the UAPS MCP client and wrapped as BaseTool
- `agent.skills`: skill names and descriptions are added to the backstory; a load_skill tool returns SKILL.md bodies (CrewAI's own skills field is not used yet)
- `agent.guardrails`: built-in guardrails run in the UAPS runtime, not as task guardrails
- `tool.approval`: the UAPS tool wrapper asks for approval before the call
- `limits.max-tool-calls`: counted by the tool wrapper; max_iter is also set
- `limits.max-tokens`: CrewAI reports usage for the whole kickoff, so the limit is checked when the agent finishes: a run over maxTokensPerRun fails, but the tokens are already spent
- `permissions.network`: HTTP tools from tools/*.yaml are refused unless their host is allowed; Python tools and CrewAI itself are not sandboxed
- `permissions.filesystem`: CrewAI has no filesystem sandbox
- `agent.strategy.plan-and-execute`: treated as tool-loop; CrewAI planning is not turned on
- `workflow.sequential`: compiled to a CrewAI Flow: @start for steps without needs, @listen(and_(...)) for the rest; each agent step is one single-task crew
- `workflow.subworkflow`: the step runs the other workflow as its own Flow
- `workflow.conditional`: evaluated inside the step's Flow method; a skipped step still completes, so listeners behave the same
- `workflow.loop`: repeated inside the step's Flow method
- `workflow.error-policy`: retry and continue are handled inside the step's Flow method; a failed step stops the Flow's remaining steps
- `workflow.human`: human steps call the approval handler you pass to run()

### Google ADK

- `agent.a2a-handoff`: a transfer_to_remote_<host> tool that sends the task to the remote agent with the UAPS A2A client (JSON-RPC, A2A 1.0 or 0.3)
- `agent.a2a-expose`: uaps serve publishes the agent's Agent Card and answers A2A SendMessage requests
- `workflow.remote-agent`: the step calls the remote agent with the UAPS A2A client
- `agent.knowledge`: a search_<pipeline> tool per pipeline, backed by the UAPS retrieval runtime (BM25 or embeddings)
- `agent.memory.long-term`: remember and recall tools backed by the UAPS memory store (a JSON Lines file per scope under .uaps/memory by default)
- `agent.structured-output`: ADK's output_schema turns off tools, so the agent is asked for JSON in its final message and the runtime validates it
- `agent.tools.mcp`: called through the UAPS MCP client (not McpToolset) so approvals and limits apply the same way on every target
- `agent.handoffs`: sub_agents with ADK's transfer_to_agent; a handoff cycle keeps only the first edge because ADK agents have one parent
- `agent.skills`: skill names and descriptions are added to the instruction; a load_skill tool returns SKILL.md bodies
- `agent.guardrails`: built-in guardrails run in the UAPS runtime, not as ADK callbacks
- `tool.approval`: the UAPS tool wrapper asks for approval before the call
- `limits.max-tool-calls`: counted by the tool wrapper; RunConfig.max_llm_calls is also set
- `limits.max-tokens`: each model response's usage_metadata is recorded in after_model_callback and the run stops once maxTokensPerRun is passed
- `permissions.network`: HTTP tools from tools/*.yaml are refused unless their host is allowed; Python tools and ADK itself are not sandboxed
- `permissions.filesystem`: ADK has no filesystem sandbox
- `agent.strategy.plan-and-execute`: treated as tool-loop; ADK planners are not configured
- `workflow.sequential`: compiled to an ADK 2 graph Workflow: one FunctionNode per step, edges from needs, a JoinNode for each fan-in; each agent step is one ADK Runner
- `workflow.subworkflow`: the step runs the other workflow as its own ADK graph Workflow
- `workflow.conditional`: evaluated inside the step's node; a skipped node still runs and records status skipped, so joins behave the same
- `workflow.loop`: repeated inside the step's node
- `workflow.error-policy`: retry and continue are handled inside the step's node
- `workflow.human`: human steps call the approval handler you pass to run()

## What cannot be translated, and why

- **Knowledge pipelines** are emulated on every target: each `pipeline:` in `knowledge` becomes a `search_<name>` tool backed by the UAPS index (BM25 or embeddings), not the framework's own retriever, so the same passages come back on every target.
- **A2A** is emulated: handoffs to `a2a:` cards are `transfer_to_remote_<host>` tools and `remote-agent` steps call the UAPS A2A client, and exposed agents are served by `uaps serve`, not by a framework's own A2A server.
- **Oracle Agent Spec** is an export, not a runtime target: `uaps build --target oracle-agentspec` writes Agent Spec JSON and lists what Agent Spec cannot carry in `EXPORT_REPORT.md` (see SPECIFICATION.md §8.5).
- **Workflows:** LangGraph compiles them to a native `StateGraph`, Google ADK to an ADK 2 graph `Workflow` and CrewAI to a `Flow`; the OpenAI Agents SDK has no workflow graph, so its workflows run in the UAPS runtime with each agent step running natively. In every graph, `when`, `loop`, `onError` and state writes are evaluated inside each step's node, because none of the frameworks expresses them the way SPECIFICATION.md §6 defines them.
- **Long-term memory** is emulated: each target gets `remember` and `recall` tools backed by the UAPS memory store, not the framework's own memory service, so memories carry over between targets.
- **Network and filesystem permissions:** declared HTTP tools are checked against `network.allow`, but none of the four frameworks sandboxes Python code. Run builds inside a container or sandbox that enforces the rest.
- **Token limits** are enforced between model calls, except on CrewAI, which reports usage only when the agent finishes.
