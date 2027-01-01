# Getting started

This guide builds a small project from nothing, runs it on two frameworks and puts it under evaluation. It takes about ten minutes and needs no API key until the last step.

## 1. Install

With [uv](https://docs.astral.sh/uv/):

```bash
git clone https://github.com/imbibe-ai/uaps && cd uaps
uv sync --extra langgraph      # add --extra google-adk, --extra crewai or --extra openai-agents as you need them
source .venv/bin/activate      # or put `uv run` in front of each command below
```

With pip:

```bash
git clone https://github.com/imbibe-ai/uaps && cd uaps
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,langgraph]"
```

CrewAI and the OpenAI Agents SDK pin incompatible versions of `openai`, so keep those two in separate environments. uv refuses to install both at once and says why.

## 2. Create a project

```bash
uaps init helpdesk && cd helpdesk
uaps validate          # ✓ helpdesk is valid: 0 error(s), 0 warning(s)
```

You now have `agent-project.yaml`, an `assistant` agent, a `smoke` eval suite, `AGENTS.md` for coding agents, and `specs/` with a constitution and a first feature (requirement ids `REQ-001` to `REQ-005`).

## 3. Add what the app needs

```bash
uaps add-tool lookup-ticket --side-effects read --agent assistant
uaps add-tool close-ticket --side-effects external --agent assistant   # approval: always by default
uaps add-skill triage --agent assistant --description "How to triage a support ticket. Use before closing anything."
uaps validate
```

Implement the stubs in `src/tools/`. The contracts in `tools/*.yaml` are what the model sees, and they are checked on every call.

Try breaking a rule to see the validator at work. In `agents/assistant/agent.yaml`, bind `{ ref: tool:close-ticket, approval: first-use }`, which is looser than the tool's own `always` (AS220). Or have a workflow step read a step that isn't upstream of it (AS304). Each problem has a code, and `uaps explain AS220` describes it.

## 4. See how it maps to frameworks

```bash
uaps portability                       # native / emulated / not enforced per feature and framework
uaps validate --target crewai -v       # what this project would lose on CrewAI
uaps build --target langgraph          # build/langgraph/: app.py, requirements.txt, Dockerfile, BUILD_REPORT.md
```

`BUILD_REPORT.md` lists every emulated feature, the effective approval rule for every agent and tool, and every permission the framework cannot enforce.

## 5. Evaluate offline

Write `evals/smoke/fixtures.py` with a scripted model:

```python
from uaps.runtime import Call, Final, Script

def assistant(run):
    if run.turn == 0:
        return Call("tool:lookup-ticket", {"query": run.input["message"]})
    return Final({"answer": "Ticket found."})

def script():
    return Script({"assistant": assistant})

TOOL_OVERRIDES = {"tool:lookup-ticket": lambda query: {"result": "T-1 open"}}
```

```bash
uaps evaluate --fixtures evals/smoke/fixtures.py                 # on the reference runtime
uaps evaluate --fixtures evals/smoke/fixtures.py -t langgraph    # the same script inside LangGraph
```

Add metrics (`builtin/contains`, `builtin/tool-called`, `builtin/llm-judge`, …), `covers: [REQ-001]`, budgets and a baseline as the feature grows. `uaps status` shows which requirements no suite covers yet.

## 6. Run with a real model

```bash
export DEFAULT_MODEL=<a model id> OPENAI_API_KEY=<key>
uaps run --target langgraph --input '{"message": "Close ticket T-1"}'
```

Before `close-ticket` runs, the terminal asks you to approve it, because it is `external`.

## Where to go next

- [SPECIFICATION.md](../SPECIFICATION.md): the rules, including the expression language and validation codes.
- [examples/](../examples/): three complete projects.
- [docs/lifecycle.md](lifecycle.md), [docs/evaluation.md](evaluation.md), [docs/portability.md](portability.md), [docs/adapters.md](adapters.md), [docs/conformance.md](conformance.md).
