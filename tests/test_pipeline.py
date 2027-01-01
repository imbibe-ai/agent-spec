"""The Pipeline kind: retrieval for agents' knowledge."""
import pytest

import uaps
from uaps.adapters import get_adapter
from uaps.runtime import Call, Final, Script, ScriptedApprovals
from uaps.runtime.memory import InMemoryStore
from uaps.runtime.retrieval import BM25, build_index, chunk, terms

OVERRIDES = {"mcp:arxiv/search_papers": lambda query: [{"title": "T"}], "mcp:arxiv/read_paper": lambda id: "body"}

DOCS = {
    "knowledge/install.md": "# Installing\n\nInstall with uv add uaps or pip install uaps.\n\nPython 3.11 or later is required.",
    "knowledge/approvals.md": "# Approvals\n\nWrite and external tools ask a person before they run.\n\nA first-use tool asks once per run.",
}


def pipeline(**spec):
    return {"apiVersion": "uaps.imbibe.ai/v1alpha1", "kind": "Pipeline", "metadata": {"name": "handbook"},
            "spec": {"description": "The UAPS handbook.", "sources": [{"path": "knowledge/*.md"}], **spec}}


def _setup(project, **spec):
    for rel, text in DOCS.items():
        project.write(rel, text)
    project.write("pipelines/handbook.yaml", pipeline(**spec))
    project.edit("agents/researcher/agent.yaml", lambda d: d["spec"].update(knowledge=["pipeline:handbook"]))


def test_chunking_paragraphs_and_fixed_windows():
    text = "\n\n".join(f"Paragraph {i} " + "word " * 20 for i in range(5))
    parts = chunk(text, "doc.md", "paragraph", 250, 0)
    assert len(parts) > 1 and all(len(p.text) <= 250 for p in parts)
    fixed = chunk("abcdefghij" * 10, "d", "fixed", 30, 10)
    assert fixed[0].text == "abcdefghij" * 3
    assert fixed[1].text == ("abcdefghij" * 3)[:30]  # windows start every 20 characters, so they overlap by 10


def test_bm25_ranks_the_relevant_passage_first():
    idx = BM25(["Install with pip or uv.", "Approvals ask a person.", "Nothing here."])
    scores = idx.scores("how do I install it")
    assert scores.index(max(scores)) == 0
    assert "install" in terms("Installing") or "install" in terms("installs")


def test_agent_searches_its_knowledge(project):
    _setup(project)
    b = uaps.load_project(project.root)
    assert uaps.validate(b).ok
    seen = {}

    def researcher(run):
        if run.turn == 0:
            return Call("pipeline:handbook", {"query": "which python version is required"})
        seen["hits"] = run.tool_results()[0]["result"]
        return Final({"papers": []})

    get_adapter("reference").run(b, "agent:researcher", {"topic": "x"}, script=Script({"researcher": researcher}),
                                 approvals=ScriptedApprovals(), tool_overrides=OVERRIDES)
    assert seen["hits"][0]["source"] == "knowledge/install.md"
    assert "Python 3.11" in seen["hits"][0]["text"]


def test_embedding_index_uses_the_embedder_and_caches_vectors(project):
    _setup(project, index={"type": "embedding", "model": "model:default"}, retrieval={"k": 1})
    calls = []

    def embedder(texts):
        calls.append(len(texts))
        return [[1.0 if "approv" in t.lower() or "ask" in t.lower() else 0.0, 1.0 if "install" in t.lower() else 0.0] for t in texts]

    b = uaps.load_project(project.root)
    assert uaps.validate(b).ok
    idx = build_index(b, "handbook", embedder=embedder)
    assert idx.search("who asks for approval", 1)[0]["source"] == "knowledge/approvals.md"
    assert (project.root / ".uaps" / "index" / "handbook.json").is_file()
    before = len(calls)
    build_index(uaps.load_project(project.root), "handbook", embedder=lambda t: embedder(t))  # a new embedder, same documents
    assert len(calls) == before  # every chunk vector came from the cache file


def test_validator_checks_pipelines(project):
    project.edit("agents/researcher/agent.yaml", lambda d: d["spec"].update(knowledge=["pipeline:missing"]))
    assert "AS209" in project.codes()
    _setup(project, sources=[{"path": "nothing/*.md"}])
    assert "AS226" in project.codes()
    _setup(project, index={"type": "embedding"})
    assert "AS227" in project.codes()


def test_memory_recall_can_rank_with_a_pipeline(project):
    _setup(project)
    project.edit("agents/researcher/agent.yaml", lambda d: d["spec"].update(
        memory={"longTerm": {"enabled": True, "store": "pipeline:handbook"}}))
    b = uaps.load_project(project.root)
    assert uaps.validate(b).ok
    seen = {}

    def researcher(run):
        if run.turn == 0:
            return [Call("memory:remember", {"text": "Installs with uv on every laptop"}),
                    Call("memory:remember", {"text": "Approvals go to the team lead"})]
        if run.turn == 1:
            return Call("memory:recall", {"query": "who handles approvals", "k": 1})
        seen["recalled"] = run.tool_results()[-1]["result"]
        return Final({"papers": []})

    get_adapter("reference").run(b, "agent:researcher", {"topic": "x"}, script=Script({"researcher": researcher}),
                                 approvals=ScriptedApprovals(), tool_overrides=OVERRIDES, memory_store=InMemoryStore())
    assert [r["text"] for r in seen["recalled"]] == ["Approvals go to the team lead"]
