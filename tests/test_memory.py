"""Long-term memory: remember and recall tools, scopes, retention and the file store."""
import datetime as dt
import json

import uaps
from uaps.adapters import get_adapter
from uaps.runtime import Call, Final, Script, ScriptedApprovals
from uaps.runtime.memory import FileMemoryStore, InMemoryStore, rank

OVERRIDES = {"mcp:arxiv/search_papers": lambda query: [{"title": "T"}], "mcp:arxiv/read_paper": lambda id: "body"}


def _enable(project, scope="agent", **extra):
    project.edit("agents/researcher/agent.yaml", lambda d: d["spec"].update(memory={"longTerm": {"enabled": True, "scope": scope, **extra}}))


def _remember_then_recall(query):
    def policy(run):
        if run.turn == 0:
            return Call("memory:remember", {"text": "Prefers papers from 2024 about retrieval."})
        if run.turn == 1:
            return Call("memory:recall", {"query": query})
        return Final({"papers": []})
    return policy


def _run(b, script, **kw):
    return get_adapter("reference").run(b, "agent:researcher", {"topic": "x"}, script=script, approvals=ScriptedApprovals(),
                                        tool_overrides=OVERRIDES, **kw)


def test_memory_persists_in_the_project_by_default(project):
    _enable(project)
    b = uaps.load_project(project.root)
    assert uaps.validate(b).ok
    _run(b, Script({"researcher": _remember_then_recall("retrieval papers")}))
    files = list((project.root / ".uaps" / "memory").glob("*.jsonl"))
    assert [f.name for f in files] == ["agent-researcher.jsonl"]
    assert json.loads(files[0].read_text().splitlines()[0])["text"].startswith("Prefers papers")

    seen = {}

    def later(run):
        if run.turn == 0:
            return Call("memory:recall", {"query": "retrieval"})
        seen["recalled"] = run.tool_results()[0]["result"]
        return Final({"papers": []})

    _run(uaps.load_project(project.root), Script({"researcher": later}))  # a new run, same agent scope
    assert seen["recalled"][0]["text"] == "Prefers papers from 2024 about retrieval."


def test_session_scope_does_not_leak_between_runs(project):
    _enable(project, scope="session")
    b = uaps.load_project(project.root)
    store = InMemoryStore()
    _run(b, Script({"researcher": _remember_then_recall("retrieval")}), memory_store=store)
    seen = {}

    def later(run):
        if run.turn == 0:
            return Call("memory:recall", {"query": "retrieval"})
        seen["recalled"] = run.tool_results()[0]["result"]
        return Final({"papers": []})

    _run(b, Script({"researcher": later}), memory_store=store)
    assert seen["recalled"] == []


def test_user_scope_separates_users(project):
    _enable(project, scope="user")
    b = uaps.load_project(project.root)
    store = InMemoryStore()
    _run(b, Script({"researcher": _remember_then_recall("retrieval")}), memory_store=store, user_id="ana")
    assert list(store.items) == ["user-ana-researcher"]


def test_memory_tools_are_listed_and_described(project):
    _enable(project)
    b = uaps.load_project(project.root)
    eng = get_adapter("reference").engine(b, memory_store=InMemoryStore(), tool_overrides=OVERRIDES)
    names = [t.name for t in eng.tools_for(b.agents["researcher"], eng.new_run(b.agents["researcher"], None))]
    assert "remember" in names and "recall" in names
    from uaps.runtime import agent_io

    assert "## Memory" in agent_io.system_instructions(b, b.agents["researcher"], json_output=False)


def test_rank_prefers_shared_terms_then_recency_and_drops_old_items():
    now = dt.datetime.now(dt.timezone.utc)
    items = [
        {"id": "1", "text": "likes tea", "at": (now - dt.timedelta(days=1)).isoformat()},
        {"id": "2", "text": "likes green tea and cakes", "at": now.isoformat()},
        {"id": "3", "text": "owns a green bike", "at": (now - dt.timedelta(days=40)).isoformat()},
    ]
    assert [r["id"] for r in rank(items, "green tea", 5, None)] == ["2", "3", "1"]
    assert [r["id"] for r in rank(items, "green tea", 5, 30)] == ["2", "1"]
    assert [r["id"] for r in rank(items, "", 2, None)] == ["3", "2"]


def test_file_store_round_trip(tmp_path):
    s = FileMemoryStore(tmp_path)
    s.add("agent-x", "Meeting moved to Friday", {"agent": "x"})
    assert FileMemoryStore(tmp_path).search("agent-x", "friday meeting", 3, None)[0]["text"] == "Meeting moved to Friday"
