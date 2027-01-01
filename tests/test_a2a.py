"""A2A: Agent Cards, the JSON-RPC server behind uaps serve, the client, remote-agent steps and handoffs."""
import json
import urllib.request

import pytest

import uaps
from uaps.a2a import A2AClient, A2AError, agent_card, handle_jsonrpc, result_value
from uaps.adapters import get_adapter
from uaps.runtime import Call, Final, Script, ScriptedApprovals, Transfer
from uaps.runtime.context import approve_all
from uaps.serve import make_server, serve_in_thread

OVERRIDES = {"mcp:arxiv/search_papers": lambda query: [{"title": "T"}], "mcp:arxiv/read_paper": lambda id: "body"}


def _expose_writer(project):
    project.edit("agents/writer/agent.yaml", lambda d: d["spec"].update(a2a={
        "expose": True, "skills": [{"id": "summarise", "name": "Summarise", "description": "Write a short summary.", "tags": ["writing"]}]}))


@pytest.fixture
def served(project):
    """The research-assistant project served on a free port, with the writer exposed over A2A."""
    _expose_writer(project)
    b = uaps.load_project(project.root)
    writer_out = {"title": "A summary", "summary": "Short.", "citations": []}
    srv = make_server(b, "reference", port=0, run_kwargs={"script": Script({"writer": lambda run: Final(writer_out)}),
                                                            "approvals": approve_all, "tool_overrides": OVERRIDES})
    serve_in_thread(srv)
    yield srv, writer_out
    srv.shutdown()
    srv.server_close()


def _get(url):
    with urllib.request.urlopen(url, timeout=10) as r:
        return json.loads(r.read())


def test_agent_card_follows_a2a_1_0(project):
    _expose_writer(project)
    b = uaps.load_project(project.root)
    card = agent_card(b, b.agents["writer"], "https://agents.example.com")
    for key in ("name", "description", "supportedInterfaces", "version", "capabilities", "defaultInputModes", "defaultOutputModes", "skills"):
        assert key in card
    assert card["supportedInterfaces"] == [{"url": "https://agents.example.com/a2a/writer", "protocolBinding": "JSONRPC", "protocolVersion": "1.0"}]
    assert card["skills"][0]["id"] == "summarise"


def test_server_publishes_cards_and_health(served):
    srv, _ = served
    assert _get(srv.public_url + "/healthz")["a2a"] == ["writer"]
    card = _get(srv.public_url + "/.well-known/agent-card.json")
    assert card["name"] == "writer"
    assert _get(srv.public_url + "/a2a/writer/.well-known/agent-card.json") == card


def test_client_calls_the_server_over_a2a_1_0(served):
    srv, writer_out = served
    out = A2AClient().send(srv.public_url + "/a2a/writer/.well-known/agent-card.json", {"papers": [], "topic": "rag"})
    assert out == writer_out


def test_server_speaks_a2a_0_3_too(served):
    srv, writer_out = served
    req = {"jsonrpc": "2.0", "id": 7, "method": "message/send",
           "params": {"message": {"kind": "message", "messageId": "m1", "role": "user",
                                  "parts": [{"kind": "data", "data": {"papers": [], "topic": "rag"}}]}}}
    r = urllib.request.Request(srv.public_url + "/a2a/writer", data=json.dumps(req).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=10) as resp:
        body = json.loads(resp.read())
    assert body["result"]["kind"] == "task" and body["result"]["status"]["state"] == "completed"
    assert result_value(body, "writer") == writer_out


def test_run_endpoint(served):
    srv, writer_out = served
    r = urllib.request.Request(srv.public_url + "/run", data=json.dumps({"target": "agent:writer", "input": {"papers": [], "topic": "x"}}).encode(),
                               headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=10) as resp:
        assert json.loads(resp.read())["output"] == writer_out


def test_workflow_remote_agent_step_calls_a_served_agent(served, project):
    srv, writer_out = served
    card = srv.public_url + "/a2a/writer/.well-known/agent-card.json"
    project.edit("workflows/research-pipeline.yaml", lambda d: d["spec"]["steps"].append(
        {"id": "remote", "type": "remote-agent", "remoteAgent": {"card": card}, "needs": ["write"],
         "with": {"papers": [], "topic": "${{ workflow.input.topic }}"}}))
    b = uaps.load_project(project.root)
    from test_runtime import happy_script

    res = get_adapter("reference").run(b, None, {"topic": "rag"}, script=happy_script(), approvals=ScriptedApprovals({"approve-papers": True}),
                                       tool_overrides=OVERRIDES)
    assert res.steps["remote"]["output"] == writer_out


def test_handoff_to_a_remote_agent(served, project):
    srv, writer_out = served
    card = srv.public_url + "/a2a/writer/.well-known/agent-card.json"
    project.edit("agents/researcher/agent.yaml", lambda d: d["spec"].update(handoffs=[{"a2a": card}]))
    b = uaps.load_project(project.root)
    host_tool = "a2a:" + card

    def researcher(run):
        return Call(host_tool, {"input": {"papers": [], "topic": "x"}})

    # the reference executor finds tools by ref
    res = get_adapter("reference").run(b, "agent:researcher", {"topic": "x"}, script=Script({"researcher": researcher}),
                                       approvals=ScriptedApprovals(), tool_overrides=OVERRIDES)
    assert res.output == writer_out
    assert res.trace.of("a2a.call")


def test_failed_and_malformed_requests():
    import asyncio

    async def boom(value):
        raise ValueError("bad input")

    r = asyncio.run(handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "SendMessage",
                                    "params": {"message": {"messageId": "m", "role": "ROLE_USER", "parts": [{"text": "hi"}]}}},
                                   boom, version_header="1.0"))
    assert r["result"]["task"]["status"]["state"] == "TASK_STATE_FAILED"
    with pytest.raises(A2AError, match="failed the task"):
        result_value(r, "agent")
    assert asyncio.run(handle_jsonrpc({"jsonrpc": "2.0", "id": 2, "method": "nope"}, boom))["error"]["code"] == -32601
    assert asyncio.run(handle_jsonrpc({"jsonrpc": "2.0", "id": 3, "method": "SendMessage", "params": {}}, boom))["error"]["code"] == -32602
