"""Offline fixtures: a scripted model that really calls the retriever, so the suite checks retrieval end to end.

    agent-spec evaluate --fixtures evals/qa-accuracy/fixtures.py [-t langgraph]
"""
import re

from agent_spec.runtime import Call, Final, Script


def answerer(run):
    if run.turn == 0:
        return Call("tool:search-docs", {"query": run.input["question"], "k": 3})
    results = [r["result"] for r in run.tool_results() if isinstance(r["result"], dict)]
    passages = results[0]["passages"] if results else []
    # a "model" that trusts only the top passage, and only if it shares at least two word stems with the question
    def stems(text):
        return {w[:5] for w in re.findall(r"[a-z0-9-]+", text.lower()) if len(w) > 2}

    top = passages[0] if passages and len(stems(run.input["question"]) & stems(passages[0]["text"])) >= 3 else None
    if top is None:
        return Final({"answer": "The documentation does not say.", "citations": []})
    return Final({"answer": top["text"], "citations": [top["source"]]})


def judge(run):
    out = run.input.get("output") or {}
    cited = set(out.get("citations", []))
    grounded = bool(cited) or "does not say" in out.get("answer", "")
    return Final({"score": 1.0 if grounded else 0.0, "explanation": "answer cites a retrieved passage" if grounded else "no citation"})


def script():
    return Script({"answerer": answerer, "eval-judge-grounded": judge})
