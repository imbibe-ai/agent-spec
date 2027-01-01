"""Reference runtime semantics (SPECIFICATION.md §5.2 and §6), run on the scripted reference target."""
import asyncio

import pytest

import uaps
from uaps.adapters import get_adapter
from uaps.runtime import (
    ApprovalDecision, Call, Final, RunError, Script, ScriptedApprovals, StepFailed, Transfer,
)
from uaps.runtime.context import LimitExceeded
from uaps.runtime.guardrails import GuardrailBlocked

from conftest import RESEARCH

PAPERS = [{"title": "T", "citation": "A (2024). T.", "findings": ["x"]}]
OVERRIDES = {"mcp:arxiv/search_papers": lambda query: [{"title": "T"}], "mcp:arxiv/read_paper": lambda id: "body"}


def happy_script(**extra):
    return Script({
        "researcher": [Call("mcp:arxiv/search_papers", {"query": "rag"}), Final({"papers": PAPERS})],
        "writer": [Final({"summary": "S [A (2024)]"})],
        **extra,
    })


def run(bundle=None, target=None, input=None, *, script=None, approvals=None, overrides=None, adapter="reference"):
    bundle = bundle or uaps.load_project(RESEARCH)
    return get_adapter(adapter).run(bundle, target, input if input is not None else {"topic": "rag"}, script=script or happy_script(),
                                    approvals=approvals or ScriptedApprovals({"approve-papers": True}),
                                    tool_overrides=OVERRIDES if overrides is None else overrides)


def test_example_workflow():
    res = run()
    assert res.output == {"summary": "S [A (2024)]"}
    assert res.state == {"papers": PAPERS}
    assert [s["status"] for s in res.steps.values()] == ["succeeded", "succeeded", "succeeded"]
    assert res.trace.tool_calls() == ["mcp:arxiv/search_papers"]


def test_rejected_human_step_fails_by_default():
    with pytest.raises(StepFailed, match="rejected"):
        run(approvals=ScriptedApprovals({"approve-papers": False}))


def test_skip_dependents_on_reject(project):
    project.edit("workflows/research-pipeline.yaml", lambda d: d["spec"]["steps"][1]["human"].update(onReject="skip-dependents"))
    res = run(uaps.load_project(project.root), approvals=ScriptedApprovals({"approve-papers": False}))
    assert res.steps["approve-papers"]["status"] == "rejected"
    assert res.steps["write"]["status"] == "skipped"
    assert res.output == {"summary": None}


def test_conditional_parallel_and_loop(project):
    def fn(d):
        steps = d["spec"]["steps"]
        steps[2]["needs"] = ["research"]  # write and check run in parallel after research
        del steps[1]
        d["spec"]["state"]["count"] = {"type": "integer"}
        steps.append({"id": "check", "type": "agent", "agent": "agent:writer", "needs": ["research"],
                      "when": "${{ length(state.papers) > 5 }}", "with": {"papers": "${{ state.papers }}"}})
        steps.append({"id": "polish", "type": "agent", "agent": "agent:writer", "needs": ["write", "check"],
                      "with": {"papers": "${{ state.papers }}"}, "loop": {"until": "${{ loop.iteration >= 2 }}", "maxIterations": 5}})
        d["spec"]["output"]["from"] = {"summary": "${{ steps.polish.output.summary }}", "checked": "${{ steps.check.status }}"}
    project.edit("workflows/research-pipeline.yaml", fn)
    b = uaps.load_project(project.root)
    assert uaps.validate(b).ok
    script = happy_script(writer=lambda run: Final({"summary": f"v{run.trace.of('agent.start').__len__()}"}))
    res = run(b, script=script)
    assert res.steps["check"]["status"] == "skipped"
    assert res.output["checked"] == "skipped"
    assert len([e for e in res.trace.of("agent.start") if e.name == "writer"]) == 3  # write once + polish twice


def test_retry_then_continue(project):
    def fn(d):
        d["spec"]["steps"][0]["onError"] = {"strategy": "retry", "maxRetries": 2}
        d["spec"]["steps"][2]["onError"] = {"strategy": "continue"}
    project.edit("workflows/research-pipeline.yaml", fn)
    attempts = {"n": 0}

    def researcher(run):
        attempts["n"] += 1
        return Final({"papers": PAPERS}) if attempts["n"] == 3 else Final({"wrong": True})

    res = run(uaps.load_project(project.root), script=happy_script(researcher=researcher, writer=[Final({"bad": 1})]))
    assert attempts["n"] == 3
    assert res.steps["write"]["status"] == "failed"


def test_tool_approval_always_and_denied(project):
    project.edit("tools/citation-formatter.yaml", lambda d: d["spec"].update(sideEffects="external", approval="always"))
    b = uaps.load_project(project.root)
    script = Script({"researcher": [Call("tool:citation-formatter", {"title": "T", "authors": ["A"], "year": 2024}), Final({"papers": PAPERS})]})
    approvals = ScriptedApprovals({"tool:citation-formatter": False})
    res = get_adapter("reference").run(b, "agent:researcher", {"topic": "x"}, script=script, approvals=approvals, tool_overrides=OVERRIDES)
    assert [r.name for r in approvals.requests] == ["tool:citation-formatter"]
    assert res.trace.of("approval")[0].data["approved"] is False
    assert not res.trace.of("tool.result")


def test_first_use_asks_once(project):
    project.edit("agents/researcher/agent.yaml", lambda d: d["spec"]["tools"].__setitem__(0, {"ref": "mcp:arxiv/search_papers", "approval": "first-use"}))
    b = uaps.load_project(project.root)
    script = Script({"researcher": [Call("mcp:arxiv/search_papers", {"query": "a"}), Call("mcp:arxiv/search_papers", {"query": "b"}), Final({"papers": []})]})
    approvals = ScriptedApprovals(default=True)
    get_adapter("reference").run(b, "agent:researcher", {"topic": "x"}, script=script, approvals=approvals, tool_overrides=OVERRIDES)
    assert [r.name for r in approvals.requests] == ["mcp:arxiv/search_papers"]


def test_undeclared_mcp_tool_needs_approval(project):
    project.edit("agent-project.yaml", lambda d: d["spec"]["mcpServers"][0].pop("toolPolicies"))
    b = uaps.load_project(project.root)
    approvals = ScriptedApprovals({"approve-papers": True})
    with pytest.raises(StepFailed):  # the script expects a result, but the denied call returns nothing useful
        run(b, approvals=approvals, script=happy_script(researcher=[Call("mcp:arxiv/search_papers", {"query": "q"}), Final({"nope": 1})]))
    assert approvals.requests[0].name == "mcp:arxiv/search_papers"


def test_max_tool_calls(project):
    project.edit("agents/researcher/agent.yaml", lambda d: d["spec"]["permissions"]["limits"].update(maxToolCalls=1))
    b = uaps.load_project(project.root)
    script = Script({"researcher": [Call("mcp:arxiv/search_papers", {"query": "a"}), Call("mcp:arxiv/search_papers", {"query": "b"}), Final({"papers": []})]})
    with pytest.raises(LimitExceeded):
        get_adapter("reference").run(b, "agent:researcher", {"topic": "x"}, script=script, tool_overrides=OVERRIDES)


def test_invalid_tool_input_is_an_error_result():
    b = uaps.load_project(RESEARCH)
    script = Script({"researcher": [Call("tool:citation-formatter", {"title": "T"}), Final({"papers": []})]})
    res = get_adapter("reference").run(b, "agent:researcher", {"topic": "x"}, script=script, tool_overrides=OVERRIDES)
    assert res.trace.of("tool.error")[0].data["code"] == "INVALID_INPUT"


def test_native_tool_runs_real_code():
    b = uaps.load_project(RESEARCH)
    script = Script({"researcher": [Call("tool:citation-formatter", {"title": "Deep RAG", "authors": ["Lee", "Kim"], "year": 2025}), Final({"papers": []})]})
    res = get_adapter("reference").run(b, "agent:researcher", {"topic": "x"}, script=script, tool_overrides=OVERRIDES)
    assert res.trace.of("tool.result")[0].data["result"] == {"citation": "Lee & Kim (2025). Deep RAG."}


def test_input_schema_and_defaults():
    b = uaps.load_project(RESEARCH)
    script = Script({"researcher": lambda run: Final({"papers": [], "n": run.input["maxPapers"]})})
    with pytest.raises(RunError, match="input schema"):
        get_adapter("reference").run(b, "agent:researcher", {"nope": 1}, script=script, tool_overrides=OVERRIDES)
    res = get_adapter("reference").run(b, "agent:researcher", {"topic": "x"}, script=script, tool_overrides=OVERRIDES)
    assert res.output["n"] == 5  # default from the input schema


def test_output_schema_is_enforced():
    b = uaps.load_project(RESEARCH)
    with pytest.raises(RunError, match="output schema"):
        get_adapter("reference").run(b, "agent:writer", {"papers": []}, script=Script({"writer": [Final({"summary": 3})]}))


def test_guardrail_redacts_and_blocks(project):
    b = uaps.load_project(project.root)
    res = get_adapter("reference").run(b, "agent:researcher", {"topic": "x"}, tool_overrides=OVERRIDES,
                                       script=Script({"researcher": [Final({"papers": [{"title": "mail me@x.org", "citation": "c", "findings": []}]})]}))
    assert res.output["papers"][0]["title"] == "mail [redacted email]"
    project.edit("agents/researcher/agent.yaml", lambda d: d["spec"]["guardrails"].append({"name": "builtin/no-secrets", "stage": "input"}))
    with pytest.raises(GuardrailBlocked):
        get_adapter("reference").run(uaps.load_project(project.root), "agent:researcher", {"topic": "sk-abcdefghijklmnopqrstu"},
                                     script=Script({"researcher": [Final({"papers": []})]}), tool_overrides=OVERRIDES)


def test_emulated_handoff():
    b = uaps.load_project(RESEARCH)
    script = Script({"researcher": [Transfer("writer", "please summarise")], "writer": [Final({"summary": "from writer"})]})
    res = get_adapter("reference").run(b, "agent:researcher", {"topic": "x"}, script=script, tool_overrides=OVERRIDES)
    assert res.output == {"summary": "from writer"}
    assert res.trace.of("handoff")[0].name == "writer"


def test_tool_step_and_subworkflow(project):
    project.write("workflows/cite.yaml", {
        "apiVersion": uaps.API_VERSION, "kind": "Workflow", "metadata": {"name": "cite"},
        "spec": {"input": {"type": "object", "properties": {"title": {"type": "string"}}},
                 "steps": [{"id": "fmt", "type": "tool", "tool": "tool:citation-formatter",
                            "with": {"title": "${{ workflow.input.title }}", "authors": ["Ng"], "year": 2020}}],
                 "output": {"from": {"citation": "${{ steps.fmt.output.citation }}"}}},
    })
    project.write("workflows/outer.yaml", {
        "apiVersion": uaps.API_VERSION, "kind": "Workflow", "metadata": {"name": "outer"},
        "spec": {"steps": [{"id": "inner", "type": "workflow", "workflow": "workflow:cite", "with": {"title": "Attention"}}],
                 "output": {"from": {"c": "${{ steps.inner.output.citation }}"}}},
    })
    b = uaps.load_project(project.root)
    assert uaps.validate(b).ok
    res = get_adapter("reference").run(b, "workflow:outer", {}, script=Script({}))
    assert res.output == {"c": "Ng (2020). Attention."}


def test_human_input_step(project):
    def fn(d):
        d["spec"]["steps"][1]["human"] = {"kind": "input", "prompt": "Extra notes?", "inputSchema": {"type": "string"}}
        d["spec"]["output"]["from"]["notes"] = "${{ steps.approve-papers.output }}"
    project.edit("workflows/research-pipeline.yaml", fn)
    res = run(uaps.load_project(project.root), approvals=ScriptedApprovals({"approve-papers": ApprovalDecision(True, value="be brief")}))
    assert res.output["notes"] == "be brief"


def test_remote_agent_failure_is_a_step_failure(project):
    project.edit("workflows/research-pipeline.yaml", lambda d: d["spec"]["steps"].append(
        {"id": "remote", "type": "remote-agent", "remoteAgent": {"card": "https://example.com/.well-known/agent-card.json"}, "needs": ["write"]}))
    b = uaps.load_project(project.root)

    async def unreachable(card, skill, args):
        raise OSError("connection refused")

    with pytest.raises(StepFailed, match="remote agent at https://example.com"):
        get_adapter("reference").run(b, None, {"topic": "rag"}, script=happy_script(), approvals=ScriptedApprovals({"approve-papers": True}),
                                     tool_overrides=OVERRIDES, remote_agent=unreachable)

    async def client(card, skill, args):
        return {"ok": card}

    res = get_adapter("reference").run(b, None, {"topic": "rag"}, script=happy_script(), approvals=ScriptedApprovals({"approve-papers": True}),
                                       tool_overrides=OVERRIDES, remote_agent=client)
    assert res.steps["remote"]["output"] == {"ok": "https://example.com/.well-known/agent-card.json"}


def test_workflow_timeout(project):
    project.edit("workflows/research-pipeline.yaml", lambda d: d["spec"].update(timeoutSeconds=0.05))

    async def slow(query):
        await asyncio.sleep(1)

    with pytest.raises(RunError, match="did not finish"):
        run(uaps.load_project(project.root), overrides={**OVERRIDES, "mcp:arxiv/search_papers": slow})


def test_skills_loader():
    b = uaps.load_project(RESEARCH)
    script = Script({"researcher": [Call("skill:load", {"name": "literature-review"}), Final({"papers": []})]})
    res = get_adapter("reference").run(b, "agent:researcher", {"topic": "x"}, script=script, tool_overrides=OVERRIDES)
    assert "Search with two or three phrasings" in res.trace.of("tool.result")[0].data["result"]
