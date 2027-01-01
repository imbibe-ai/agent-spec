"""One test per validation rule. Each mutates a copy of the example and checks the code."""
import pytest

import uaps
from uaps.diagnostics import CODES

from conftest import EXAMPLES, RESEARCH

R = "agents/researcher/agent.yaml"
W = "workflows/research-pipeline.yaml"
T = "tools/citation-formatter.yaml"
E = "evals/research-quality/eval.yaml"
M = "agent-project.yaml"


def test_example_projects_have_no_errors():
    for p in sorted(x for x in EXAMPLES.iterdir() if (x / "agent-project.yaml").is_file()):
        report = uaps.validate(p)
        assert report.ok, [d.format(p) for d in report.errors]


def test_example_warnings_are_expected():
    report = uaps.validate(RESEARCH)
    assert report.diagnostics.codes() == ["AS404"]  # ragas/faithfulness needs the ragas runner


def test_every_code_is_documented():
    spec = (RESEARCH.parent.parent / "SPECIFICATION.md").read_text()
    missing = [c for c in CODES if c not in spec]
    assert not missing, f"codes missing from SPECIFICATION.md: {missing}"


def _set(path, value):
    def fn(doc):
        cur = doc
        for k in path[:-1]:
            cur = cur[k]
        cur[path[-1]] = value
    return fn


def _del(path):
    def fn(doc):
        cur = doc
        for k in path[:-1]:
            cur = cur[k]
        del cur[path[-1]]
    return fn


CASES = [
    # (code, file, mutation)
    ("AS001", T, lambda d: "kind: [unclosed"),
    ("AS002", T, _set(["kind"], "Gadget")),
    ("AS003", T, _set(["apiVersion"], "uaps.imbibe.ai/v9")),
    ("AS100", T, _del(["spec", "sideEffects"])),
    ("AS101", T, _set(["metadata", "name"], "other-name")),
    ("AS105", R, _set(["spec", "input", "type"], "not-a-type")),
    ("AS201", R, _set(["spec", "model"], "model:missing")),
    ("AS202", R, _set(["spec", "tools", 2], "tool:missing")),
    ("AS203", R, _set(["spec", "tools", 0], "mcp:github/create_issue")),
    ("AS204", R, _set(["spec", "tools", 0], "mcp:arxiv/delete_everything")),
    ("AS205", R, _set(["spec", "skills", 0], "skill:missing")),
    ("AS206", R, _set(["spec", "handoffs", 0], "agent:missing")),
    ("AS207", W, lambda d: d["spec"]["steps"].append({"id": "sub", "type": "workflow", "workflow": "workflow:missing"})),
    ("AS208", R, _set(["spec", "instructions"], {"prompt": "prompt:missing"})),
    ("AS209", R, _set(["spec", "knowledge"], ["pipeline:papers-index"])),
    ("AS210", R, _set(["spec", "instructions"], {"file": "missing.md"})),
    ("AS211", T, _set(["spec", "implementation"], {"python": "src/nope.py:f"})),
    ("AS212", E, _set(["spec", "dataset", "path"], "datasets/missing.jsonl")),
    ("AS213", M, _set(["spec", "entrypoint"], "agent:missing")),
    ("AS214", R, _set(["spec", "handoffs", 0], "agent:researcher")),
    ("AS215", E, _set(["spec", "target"], "skill:literature-review")),
    ("AS221", M, _del(["spec", "mcpServers", 0, "toolPolicies", "read_paper"])),
    ("AS222", M, _set(["spec", "mcpServers", 0, "toolPolicies", "ghost"], {"sideEffects": "none"})),
    ("AS300", W, _set(["spec", "steps", 2, "id"], "research")),
    ("AS301", W, _set(["spec", "steps", 2, "needs"], ["nowhere"])),
    ("AS302", W, _set(["spec", "steps", 0, "needs"], ["write"])),
    ("AS303", W, _set(["spec", "steps", 2, "when"], "${{ state.papers == }}")),
    ("AS304", W, _set(["spec", "steps", 0, "with", "topic"], "${{ steps.write.output.summary }}")),
    ("AS305", W, _set(["spec", "steps", 0, "writes"], {"undeclared": "${{ steps.research.output }}"})),
    ("AS306", W, _set(["spec", "steps", 0, "with", "topic"], "${{ workflow.input.subject }}")),
    ("AS307", W, _set(["spec", "steps", 0, "with", "colour"], "blue")),
    ("AS308", W, _del(["spec", "steps", 0, "with", "topic"])),
    ("AS309", W, _set(["spec", "steps", 0, "with", "maxPapers"], 500)),
    ("AS310", W, lambda d: d["spec"]["steps"].append({"id": "again", "type": "workflow", "workflow": "workflow:research-pipeline", "needs": ["write"]})),
    ("AS311", W, _del(["spec", "steps", 0, "writes"])),
    ("AS312", W, _set(["spec", "steps", 0, "with", "topic"], "${{ env.TOPIC }}")),
    ("AS401", E, _set(["spec", "metrics", 0, "metric"], "builtin/vibes")),
    ("AS402", E, _del(["spec", "metrics", 1, "judge"])),
    ("AS403", E, _set(["spec", "covers"], ["REQ-999"])),
    ("AS404", E, None),  # present in the example already
    ("AS500", R, _set(["spec", "role"], "Use key sk-abcdefghijklmnopqrstuvwxyz0123 to search")),
    ("AS501", M, _set(["spec", "models", "default", "model"], "${UNDEFINED_MODEL}")),
    ("AS502", M, _set(["spec", "models", "judge", "apiKey"], "secret:UNLISTED_KEY")),
]


@pytest.mark.parametrize("code, rel, mutate", CASES, ids=[c[0] for c in CASES])
def test_rule(project, code, rel, mutate):
    if mutate is not None:
        project.edit(rel, mutate)
    assert code in project.codes()


def test_every_code_has_a_test():
    tested = {c[0] for c in CASES} | {
        "AS010",  # test_loader.test_missing_manifest
        "AS011", "AS012", "AS220", "AS700", "AS701", "AS702", "AS703", "AS102", "AS103", "AS104", "AS405", "AS406", "AS600",  # below / test_loader
            "AS223",  # test_limits
            "AS224", "AS225",  # test_policy
            "AS226", "AS227",  # test_pipeline
            "AS228", "AS229",  # test_deploy
    }
    assert set(CODES) <= tested, sorted(set(CODES) - tested)


def test_approval_can_only_get_stricter(project):
    project.edit(M, _set(["spec", "mcpServers", 0, "toolPolicies", "search_papers"], {"sideEffects": "read", "approval": "always"}))
    project.edit(R, _set(["spec", "tools", 0], {"ref": "mcp:arxiv/search_papers", "approval": "first-use"}))
    assert "AS220" in project.codes()
    project.edit(R, _set(["spec", "tools", 0], {"ref": "mcp:arxiv/search_papers", "approval": "always"}))
    assert "AS220" not in project.codes()


def test_duplicate_names(project):
    project.write("tools/copy.yaml", project.read(T))
    assert "AS011" in project.codes()


def test_second_project_document(project):
    project.write("tools/second.yaml", project.read(M))
    assert "AS012" in project.codes()


def test_skill_without_frontmatter(project):
    project.write("skills/literature-review/SKILL.md", "# no frontmatter\n")
    assert "AS102" in project.codes()


def test_skill_folder_mismatch(project):
    (project.root / "skills" / "literature-review").rename(project.root / "skills" / "lit-review")
    codes = project.codes()
    assert "AS103" in codes and "AS205" in codes


def test_bad_dataset_line(project):
    project.write("evals/research-quality/datasets/golden.jsonl", '{"id": "a", "input": {}}\nnot json\n')
    assert "AS405" in project.codes()


def test_duplicate_case_ids(project):
    project.write("evals/research-quality/datasets/golden.jsonl", '{"id": "a", "input": {}}\n{"id": "a", "input": {}}\n')
    assert "AS406" in project.codes()


def test_skill_required_tool_missing(project):
    project.edit(R, lambda d: d["spec"]["tools"].remove("mcp:arxiv/read_paper"))
    assert "AS600" in project.codes()


def test_prompt_version_must_match(project):
    project.write("prompts/researcher-system.md", "---\nversion: 1.0.0\n---\nYou research.\n")
    project.edit(R, _set(["spec", "instructions"], {"prompt": "prompt:researcher-system@1.0.0"}))
    assert "AS208" not in project.codes()
    project.edit(R, _set(["spec", "instructions"], {"prompt": "prompt:researcher-system@2.0.0"}))
    assert "AS208" in project.codes()


def test_upstream_rule_allows_transitive_needs(project):
    # write needs approve-papers which needs research, so write may read research's output
    project.edit(W, _set(["spec", "steps", 2, "with", "papers"], "${{ steps.research.output.papers }}"))
    assert "AS304" not in project.codes()


def test_parallel_and_conditional_steps_validate(project):
    def fn(d):
        d["spec"]["state"]["notes"] = {"type": "string"}
        d["spec"]["steps"].insert(1, {
            "id": "second-opinion", "type": "agent", "agent": "agent:writer", "needs": ["research"],
            "when": "${{ length(state.papers) > 3 }}", "with": {"papers": "${{ state.papers }}"},
            "writes": {"notes": "${{ steps.second-opinion.output.summary }}"},
        })
    project.edit(W, fn)
    assert uaps.validate(project.root).ok


def test_report_to_dict(project):
    d = uaps.validate(project.root).to_dict()
    assert d["ok"] is True and d["warnings"] == 1
    assert d["diagnostics"][0]["file"] == E
