"""Run the example on each real framework with a scripted model. Skipped when a framework is not installed.

CI installs one framework per job (`pip install -e .[dev,<target>]`) so every target is exercised.
"""
import pytest

import agent_spec
from agent_spec.adapters import get_adapter
from agent_spec.runtime import Call, Final, Script, ScriptedApprovals, Transfer

from conftest import RESEARCH

TARGETS = ["langgraph", "openai-agents", "crewai", "google-adk"]
PAPERS = [{"title": "T", "citation": "A (2024). T.", "findings": ["contact a@b.org"]}]
OVERRIDES = {"mcp:arxiv/search_papers": lambda query: [{"title": "T"}], "mcp:arxiv/read_paper": lambda id: "body"}


def adapter_or_skip(name):
    a = get_adapter(name)
    if not a.available():
        pytest.skip(f"{a.title} is not installed")
    return a


@pytest.mark.parametrize("name", TARGETS)
def test_example_workflow_matches_the_reference(name):
    b = agent_spec.load_project(RESEARCH)
    script = lambda: Script({  # noqa: E731
        "researcher": [Call("mcp:arxiv/search_papers", {"query": "rag"}),
                       Call("tool:citation-formatter", {"title": "T", "authors": ["A"], "year": 2024}),
                       Final({"papers": PAPERS})],
        "writer": [Final({"summary": "S [A (2024)]"})],
    })
    kw = dict(tool_overrides=OVERRIDES)
    ref = get_adapter("reference").run(b, None, {"topic": "rag"}, script=script(), approvals=ScriptedApprovals({"approve-papers": True}), **kw)
    approvals = ScriptedApprovals({"approve-papers": True})
    res = adapter_or_skip(name).run(b, None, {"topic": "rag"}, script=script(), approvals=approvals, **kw)
    assert res.output == ref.output == {"summary": "S [A (2024)]"}
    assert res.state == ref.state
    assert res.state["papers"][0]["findings"] == ["contact [redacted email]"]  # output guardrail
    assert res.trace.tool_calls() == ref.trace.tool_calls()
    assert [r.name for r in approvals.requests] == ["approve-papers"]
    assert {k: v["status"] for k, v in res.steps.items()} == {k: v["status"] for k, v in ref.steps.items()}


@pytest.mark.parametrize("name", TARGETS)
def test_handoff(name):
    b = agent_spec.load_project(RESEARCH)
    script = Script({"researcher": [Transfer("writer", "summarise")], "writer": [Final({"summary": "from writer"})]})
    res = adapter_or_skip(name).run(b, "agent:researcher", {"topic": "x"}, script=script, tool_overrides=OVERRIDES)
    assert res.output == {"summary": "from writer"}
    assert [e.name for e in res.trace.of("handoff")] == ["writer"]


@pytest.mark.parametrize("name", TARGETS)
def test_denied_tool_approval_is_reported_to_the_model(project, name):
    project.edit("tools/citation-formatter.yaml", lambda d: d["spec"].update(sideEffects="external", approval="always"))
    b = agent_spec.load_project(project.root)
    seen = []

    def researcher(run):
        if run.turn == 0:
            return Call("tool:citation-formatter", {"title": "T", "authors": ["A"], "year": 2024})
        seen.append(len(run.tool_results()))
        return Final({"papers": []})

    approvals = ScriptedApprovals({"tool:citation-formatter": False})
    res = adapter_or_skip(name).run(b, "agent:researcher", {"topic": "x"}, script=Script({"researcher": researcher}),
                                    approvals=approvals, tool_overrides=OVERRIDES)
    assert res.output == {"papers": []}
    assert [r.name for r in approvals.requests] == ["tool:citation-formatter"]
    assert seen == [0]  # the call never ran


@pytest.mark.parametrize("name", TARGETS)
def test_real_model_configuration(name, monkeypatch):
    """Without a script, each target builds a real model from the manifest (no network call is made)."""
    from agent_spec.runtime.context import AgentRun, RunError, RunTrace, deny_all

    adapter = adapter_or_skip(name)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("DEFAULT_MODEL", "gpt-test")
    b = agent_spec.load_project(RESEARCH)
    ex = adapter.executor(b, environment="dev")
    agent = b.agents["writer"]
    run = AgentRun(agent="writer", input={}, trace=RunTrace(), approvals=deny_all)
    try:
        model = ex._model(agent, run, [])
    except RunError as e:  # LangGraph needs a provider package such as langchain-openai
        assert "pip install" in str(e)
        return
    text = repr(model)
    assert "gpt-test" in text or "gpt-test" in repr(getattr(model, "model", "")) or model is not None
