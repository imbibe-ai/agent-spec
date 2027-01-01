"""MCP tools through real stdio and streamable HTTP servers. Skipped when the mcp package is not installed."""
import os
import socket
import subprocess
import sys
import time

import pytest

import uaps
from uaps.adapters import get_adapter
from uaps.runtime import Call, Final, Script, ScriptedApprovals

from conftest import ROOT

pytest.importorskip("mcp")

SERVER = ROOT / "tests" / "fixtures" / "papers_mcp_server.py"


def test_mcp_tools_are_called_and_filtered(project):
    def fn(d):
        srv = d["spec"]["mcpServers"][0]
        srv["command"] = sys.executable
        srv["args"] = [str(SERVER)]
    project.edit("agent-project.yaml", fn)
    b = uaps.load_project(project.root)
    seen = {}

    def researcher(run):
        if run.turn == 0:
            return Call("mcp:arxiv/search_papers", {"query": "rag"})
        seen["result"] = run.tool_results()[0]["result"]
        return Final({"papers": []})

    get_adapter("reference").run(b, "agent:researcher", {"topic": "x"}, script=Script({"researcher": researcher}),
                                 approvals=ScriptedApprovals())
    assert seen["result"] == [{"title": "Paper about rag"}] or seen["result"] == {"result": [{"title": "Paper about rag"}]}


def test_mcp_pool_only_exposes_allowed_tools(project):
    import asyncio

    from uaps.runtime.mcp import McpPool

    project.edit("agent-project.yaml", lambda d: d["spec"]["mcpServers"][0].update(command=sys.executable, args=[str(SERVER)]))
    b = uaps.load_project(project.root)

    async def go():
        async with McpPool(b, ["arxiv"]) as pool:
            return pool.has("mcp:arxiv/search_papers"), pool.has("mcp:arxiv/delete_library"), pool.describe("mcp:arxiv/search_papers")

    allowed, hidden, (desc, schema) = asyncio.run(go())
    assert allowed and not hidden
    assert "query" in schema["properties"]


@pytest.fixture
def http_server():
    """The fixture server on streamable HTTP, guarded by a bearer token."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {**os.environ, "FIXTURE_TOKEN": "t0ken-for-tests"}
    proc = subprocess.Popen([sys.executable, str(SERVER), "--http", str(port)], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    deadline = time.time() + 20
    while time.time() < deadline:
        if proc.poll() is not None:
            pytest.fail("MCP HTTP fixture exited: " + proc.stderr.read().decode())
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                break
        time.sleep(0.1)
    else:
        proc.kill()
        pytest.fail("MCP HTTP fixture did not start")
    yield f"http://127.0.0.1:{port}/mcp"
    proc.terminate()
    proc.wait(10)


def _http_manifest(url, token_ref="secret:PAPERS_TOKEN"):
    def fn(d):
        srv = d["spec"]["mcpServers"][0]
        for k in ("command", "args"):
            srv.pop(k, None)
        srv.update(transport="streamable-http", url=url, auth={"type": "bearer", "token": token_ref})
    return fn


def test_mcp_over_streamable_http_with_bearer_token(project, http_server, monkeypatch):
    monkeypatch.setenv("PAPERS_TOKEN", "t0ken-for-tests")
    project.edit("agent-project.yaml", _http_manifest(http_server))
    b = uaps.load_project(project.root)
    assert uaps.validate(b).ok
    seen = {}

    def researcher(run):
        if run.turn == 0:
            return Call("mcp:arxiv/search_papers", {"query": "http"})
        seen["result"] = run.tool_results()[0]["result"]
        return Final({"papers": []})

    get_adapter("reference").run(b, "agent:researcher", {"topic": "x"}, script=Script({"researcher": researcher}),
                                 approvals=ScriptedApprovals())
    assert seen["result"] in ([{"title": "Paper about http"}], {"result": [{"title": "Paper about http"}]})


def test_mcp_over_http_only_exposes_allowed_tools(project, http_server, monkeypatch):
    import asyncio

    from uaps.runtime.mcp import McpPool

    monkeypatch.setenv("PAPERS_TOKEN", "t0ken-for-tests")
    project.edit("agent-project.yaml", _http_manifest(http_server))
    b = uaps.load_project(project.root)

    async def go():
        async with McpPool(b, ["arxiv"]) as pool:
            return pool.has("mcp:arxiv/read_paper"), pool.has("mcp:arxiv/delete_library")

    assert asyncio.run(go()) == (True, False)


def test_mcp_over_http_without_the_token_fails(project, http_server, monkeypatch):
    import asyncio

    from uaps.runtime.mcp import McpPool

    monkeypatch.delenv("PAPERS_TOKEN", raising=False)
    project.edit("agent-project.yaml", _http_manifest(http_server))
    b = uaps.load_project(project.root)

    async def go():
        async with McpPool(b, ["arxiv"]):
            pass

    with pytest.raises(BaseException):
        asyncio.run(go())
