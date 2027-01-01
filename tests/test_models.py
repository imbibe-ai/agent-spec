import uaps
from uaps.models import Agent, ToolBinding
from uaps.policy import resolve_tool, stricter

from conftest import RESEARCH


def test_documents_round_trip_unchanged():
    bundle = uaps.load_project(RESEARCH)
    docs = list(bundle.documents())
    assert len(docs) == 7  # manifest, 2 agents, tool, workflow, eval suite, deployment
    for d in docs:
        assert d.doc.to_doc() == d.raw, d.path


def test_typed_access():
    b = uaps.load_project(RESEARCH)
    r = b.agents["researcher"].doc
    assert r.spec.permissions.limits.max_tool_calls == 30
    assert [t.ref for t in r.spec.tool_bindings()][-1] == "tool:citation-formatter"
    assert b.workflows["research-pipeline"].doc.spec.steps[0].with_["maxPapers"] == 5
    assert b.project.spec.mcp_server("arxiv").tool_policies["read_paper"].side_effects == "read"
    assert b.resolve("model:judge").provider == "anthropic"
    assert b.instructions_text(b.agents["writer"]).startswith("Write a summary")
    assert b.instructions_text(b.agents["researcher"])


def test_extensions_are_kept():
    raw = {
        "apiVersion": uaps.API_VERSION, "kind": "Agent", "metadata": {"name": "a"},
        "spec": {"role": "r", "instructions": {"text": "t"}, "model": "model:default", "x-langgraph": {"recursionLimit": 5}},
    }
    a = Agent.model_validate(raw)
    assert a.spec.extension("langgraph") == {"recursionLimit": 5}
    assert a.to_doc() == raw


def test_effective_approval():
    b = uaps.load_project(RESEARCH)
    agent = b.agents["researcher"].doc
    assert resolve_tool(b, agent, ToolBinding(ref="tool:citation-formatter")).approval == "never"
    assert resolve_tool(b, agent, ToolBinding(ref="mcp:arxiv/search_papers", approval="first-use")).approval == "first-use"
    assert stricter("first-use", "always") == "always"
    agent.spec.permissions.require_approval_for = ["read"]
    assert resolve_tool(b, agent, ToolBinding(ref="mcp:arxiv/search_papers")).approval == "always"
