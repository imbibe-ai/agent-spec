# Writing a build target

A build target (adapter) turns an Agent Spec project into something that runs on one framework. The four built-in targets are in `src/agent_spec/adapters/`; a third-party target is a Python package that registers an entry point:

```toml
[project.entry-points."agent_spec.adapters"]
my-framework = "my_package.adapter:MyFrameworkAdapter"
```

After `pip install`, `agent-spec targets` lists it and `agent-spec build --target my-framework` uses it.

## What an adapter provides

```python
from agent_spec.adapters.base import Adapter, Support

class MyFrameworkAdapter(Adapter):
    name = "my-framework"          # used in targets: and --target
    title = "My Framework"
    requirement = "my-framework>=2" # written to the build's requirements.txt
    module = "my_framework"        # importable when the framework is installed
    extra = "my-framework"
    support = {"agent.instructions": Support.NATIVE, "agent.handoffs": Support.EMULATED, ...}
    notes = {"agent.handoffs": "how it is emulated, in one sentence"}
    native_handoffs = False        # True if the executor maps handoffs to the framework's own

    def executor(self, bundle, *, script=None, environment=None):
        return MyExecutor(bundle, script, environment)
```

`support` says, for each feature in `agent_spec.adapters.FEATURES`, whether the target supports it natively, emulates it, cannot enforce it, or does not support it. A missing feature counts as unsupported, so builds that use it fail with AS700. Every emulated or not-enforced feature should have a note; the notes go into build reports and [portability.md](portability.md).

## The executor

The executor runs **one agent** in the framework:

```python
class MyExecutor:
    native_structured_output = False

    async def run_agent(self, engine, agent, message, tools, run):
        # agent:   the Loaded[Agent] to run
        # message: the user message (the agent's input, as JSON text)
        # tools:   PortableTool objects, already filtered, with approval rules applied
        # run:     the AgentRun (trace, limits, approvals)
        ...
        return final_answer_text_or_dict
```

Wrap each `PortableTool` in the framework's tool type and call `agent_spec.adapters._common.invoke(tool, args, run)` from it. That one call validates input, asks for approval, counts calls, runs the implementation and records the trace, so approvals and limits behave the same on every target.

Build the system prompt with `agent_spec.runtime.agent_io.system_instructions(bundle, agent, json_output=not native_structured_output)`.

Everything else (input and output schemas, guardrails, handoff emulation, workflows, human steps, state, expressions) is done by `agent_spec.runtime.Engine`. An adapter that can run workflows natively subclasses `Engine` and overrides `run_workflow`, as the LangGraph target does, reusing `Engine.execute_step` inside each node so step semantics stay identical.

## Scripted models and conformance

`executor(..., script=Script(...))` must replace the LLM with a fake model that follows the script: on each model call, take `script.next(run)` and turn it into the framework's own response type (a tool call, several tool calls, a handoff, or a final answer). See `_scripted_model` in `openai_agents.py` or `_scripted_chat_model` in `langgraph.py`.

With that in place, the conformance suite (`agent_spec.conformance`) runs the same scenarios on your target and on the reference target and compares outputs, tool calls, approvals and step statuses.
