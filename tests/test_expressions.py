import pytest

from agent_spec import expressions as ex

CTX = {
    "workflow": {"input": {"topic": "rag", "n": 3}},
    "steps": {"approve-papers": {"output": {"approved": True}, "status": "succeeded"}, "research": {"output": {"papers": [{"t": "a"}, {"t": "b"}]}}},
    "state": {"papers": [], "label": "x"},
    "loop": {"iteration": 2},
}


@pytest.mark.parametrize(
    "expr, expected",
    [
        ("workflow.input.topic", "rag"),
        ("steps.approve-papers.output.approved", True),
        ("steps.research.output.papers[1].t", "b"),
        ("steps['approve-papers'].status == 'succeeded'", True),
        ("length(steps.research.output.papers) >= 2", True),
        ("workflow.input.n > 2 && state.label == 'x'", True),
        ("!state.papers", False),  # empty list is truthy, like GitHub Actions
        ("state.missing || 'fallback'", "fallback"),
        ("contains('Hello World', 'world')", True),
        ("contains(fromJSON('[1,2]'), 2)", True),
        ("coalesce(state.nope, null, 7)", 7),
        ("join(fromJSON('[\"a\",\"b\"]'), '-')", "a-b"),
        ("startsWith(workflow.input.topic, 'R')", True),
        ("loop.iteration < 3", True),
        ("1 < 'a'", False),
        ("-1.5 < 0", True),
        ("toJSON(workflow.input)", '{"n": 3, "topic": "rag"}'),
    ],
)
def test_evaluate(expr, expected):
    assert ex.evaluate(ex.parse(expr), CTX) == expected


def test_whole_string_keeps_type_and_interpolation_makes_strings():
    assert ex.render("${{ steps.research.output.papers }}", CTX) == [{"t": "a"}, {"t": "b"}]
    assert ex.render("Topic: ${{ workflow.input.topic }} (${{ workflow.input.n }})", CTX) == "Topic: rag (3)"
    assert ex.render({"a": ["${{ loop.iteration }}"]}, CTX) == {"a": [2]}


@pytest.mark.parametrize("bad", ["", "workflow.", "env.SECRET", "foo(1)", "a = b", "(state.x", "length()", "steps.x +"])
def test_syntax_errors(bad):
    with pytest.raises(ex.ExpressionError):
        ex.parse(bad)


def test_paths_are_reported():
    node = ex.parse("steps.a.output.x == state.b && workflow.input.c")
    assert sorted(p.dotted() for p in ex.paths(node)) == ["state.b", "steps.a.output.x", "workflow.input.c"]


def test_truthiness():
    assert [ex.truthy(v) for v in (None, False, 0, "", [], {}, "0")] == [False, False, False, False, True, True, True]
