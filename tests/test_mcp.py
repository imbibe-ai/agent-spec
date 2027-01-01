"""MCP tools through a real stdio server. Skipped when the mcp package is not installed."""
import sys

import pytest

import agent_spec
from agent_spec.adapters import get_adapter
from agent_spec.runtime import Call, Final, Script, ScriptedApprovals

from conftest import ROOT

pytest.importorskip("mcp")

SERVER = ROOT / "tests" / "fixtures" / "papers_mcp_server.py"


def test_mcp_tools_are_called_and_filtered(project):
    def fn(d):
        srv = d["spec"]["mcpServers"][0]
        srv["command"] = sys.executable
        srv["args"] = [str(SERVER)]
    project.edit("agent-project.yaml", fn)
    b = agent_spec.load_project(project.root)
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

    from agent_spec.runtime.mcp import McpPool

    project.edit("agent-project.yaml", lambda d: d["spec"]["mcpServers"][0].update(command=sys.executable, args=[str(SERVER)]))
    b = agent_spec.load_project(project.root)

    async def go():
        async with McpPool(b, ["arxiv"]) as pool:
            return pool.has("mcp:arxiv/search_papers"), pool.has("mcp:arxiv/delete_library"), pool.describe("mcp:arxiv/search_papers")

    allowed, hidden, (desc, schema) = asyncio.run(go())
    assert allowed and not hidden
    assert "query" in schema["properties"]
