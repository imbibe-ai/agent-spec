"""Offline fixtures for the research-quality suite.

    agent-spec evaluate --fixtures evals/research-quality/fixtures.py                 # reference target
    agent-spec evaluate --fixtures evals/research-quality/fixtures.py -t langgraph    # a real framework, scripted model

A scripted model stands in for the LLM and the arXiv MCP server is replaced
by a small in-memory catalogue, so the suite runs in CI without keys or network.
Run without --fixtures to evaluate with the real models and MCP server.
"""
from agent_spec.runtime import Call, Final, Script, ScriptedApprovals

CATALOGUE = {
    "retrieval-augmented generation evaluation": [
        {"title": "Evaluating RAG Pipelines", "authors": ["Lee", "Park"], "year": 2024},
        {"title": "Faithfulness Metrics for Grounded Generation", "authors": ["Moreau"], "year": 2025},
        {"title": "A Survey of Retrieval Benchmarks", "authors": ["Singh", "Okafor", "Chen"], "year": 2023},
    ],
    "tool-use benchmarks for LLM agents": [
        {"title": "ToolBench Revisited", "authors": ["Garcia"], "year": 2025},
        {"title": "Measuring Agent Reliability with pass^k", "authors": ["Ito", "Novak"], "year": 2024},
        {"title": "Function Calling in the Wild", "authors": ["Haddad"], "year": 2024},
    ],
}


def search_papers(query: str) -> list[dict]:
    return CATALOGUE.get(query, [])


def read_paper(id: str) -> str:
    return f"Abstract and conclusion of {id}."


TOOL_OVERRIDES = {"mcp:arxiv/search_papers": search_papers, "mcp:arxiv/read_paper": read_paper}


def researcher(run):
    """Search, format a citation for each hit, then return the papers."""
    hits = [r["result"] for r in run.tool_results() if isinstance(r["result"], list)]
    if run.turn == 0:
        return Call("mcp:arxiv/search_papers", {"query": run.input["topic"]})
    found = hits[0] if hits else []
    cited = [r["result"]["citation"] for r in run.tool_results() if isinstance(r["result"], dict)]
    if len(cited) < len(found):
        p = found[len(cited)]
        return Call("tool:citation-formatter", {"title": p["title"], "authors": p["authors"], "year": p["year"]})
    return Final({"papers": [{"title": p["title"], "citation": c, "findings": [f"{p['title']} reports a result."]}
                             for p, c in zip(found, cited)]})


def writer(run):
    papers = run.input.get("papers", [])
    if not papers:
        return Final({"summary": "No papers were found on this topic."})
    return Final({"summary": " ".join(f"{p['findings'][0]} ({p['citation']})" for p in papers)})


def judge(run):
    summary = (run.input.get("output") or {}).get("summary", "")
    return Final({"score": 1.0 if summary else 0.0, "explanation": "every claim carries a citation" if summary else "empty summary"})


def script():
    return Script({"researcher": researcher, "writer": writer, "eval-judge-cites-every-claim": judge})


def approvals():
    return ScriptedApprovals({"approve-papers": True})
