"""The Policy kind: rules that tighten what agents may do."""
import pytest

import uaps
from uaps.adapters import get_adapter
from uaps.policy import effective_guardrails, effective_permissions, resolved_tools
from uaps.runtime import Final, RunError, Script, ScriptedApprovals
from uaps.runtime.guardrails import GuardrailBlocked

OVERRIDES = {"mcp:arxiv/search_papers": lambda query: [{"title": "T"}], "mcp:arxiv/read_paper": lambda id: "body"}


def policy(name, **spec):
    return {"apiVersion": "uaps.imbibe.ai/v1alpha1", "kind": "Policy", "metadata": {"name": name}, "spec": spec}


def test_project_policy_tightens_every_agent(project):
    project.write("policies/strict.yaml", policy(
        "strict", description="House rules",
        permissions={"requireApprovalFor": ["read"], "limits": {"maxToolCalls": 5, "timeoutSeconds": 60}},
        guardrails=[{"name": "builtin/no-secrets", "stage": "input"}]))
    project.edit("agent-project.yaml", lambda d: d["spec"].update(policies=["policy:strict"]))
    b = uaps.load_project(project.root)
    assert uaps.validate(b).ok
    researcher = b.agents["researcher"].doc
    perms = effective_permissions(b, researcher)
    assert perms.limits.max_tool_calls == 5          # 30 in the agent, 5 in the policy
    assert perms.limits.timeout_seconds == 60        # 300 in the agent
    assert perms.limits.max_tokens_per_run == 200000  # only the agent sets it
    assert set(perms.require_approval_for) == {"read", "write", "external"}
    # read tools now always ask
    assert all(rt.approval == "always" for rt in resolved_tools(b, b.agents["researcher"]) if rt.side_effects == "read")
    assert ("builtin/no-secrets", "input") in {(g.name, g.stage) for g in effective_guardrails(b, researcher)}


def test_policy_guardrail_runs(project):
    project.write("policies/no-secrets.yaml", policy("no-secrets", guardrails=[{"name": "builtin/no-secrets", "stage": "input"}]))
    project.edit("agents/researcher/agent.yaml", lambda d: d["spec"].update(policies=["policy:no-secrets"]))
    b = uaps.load_project(project.root)
    with pytest.raises(GuardrailBlocked):
        get_adapter("reference").run(b, "agent:researcher", {"topic": "key sk-abcdefghijklmnopqrstuv"},
                                     script=Script({"researcher": [Final({"papers": []})]}), approvals=ScriptedApprovals(),
                                     tool_overrides=OVERRIDES)


def test_network_allow_lists_intersect(project):
    project.write("policies/net.yaml", policy("net", permissions={"network": {"allow": ["api.example.com", "export.arxiv.org"]}}))
    project.edit("agents/researcher/agent.yaml", lambda d: d["spec"].update(policies=["policy:net"]) or d["spec"]["permissions"].update(
        network={"allow": ["export.arxiv.org", "other.example.com"]}))
    b = uaps.load_project(project.root)
    assert effective_permissions(b, b.agents["researcher"].doc).network.allow == ["export.arxiv.org"]


def test_unknown_policy_is_an_error(project):
    project.edit("agents/researcher/agent.yaml", lambda d: d["spec"].update(policies=["policy:missing"]))
    assert "AS224" in project.codes()
    project.edit("agents/researcher/agent.yaml", lambda d: d["spec"].update(policies=[]))
    project.edit("agent-project.yaml", lambda d: d["spec"].update(policies=["policy:missing"]))
    assert "AS224" in project.codes()


@pytest.mark.parametrize("tools", [{"deny": ["mcp:arxiv/*"]}, {"deny": ["mcp:arxiv/search_papers"]}, {"maxSideEffects": "none"}])
def test_policy_forbids_a_binding(project, tools):
    project.write("policies/locked.yaml", policy("locked", tools=tools))
    project.edit("agents/researcher/agent.yaml", lambda d: d["spec"].update(policies=["policy:locked"]))
    assert "AS225" in project.codes()
    b = uaps.load_project(project.root)
    with pytest.raises(RunError, match="cannot bind"):
        get_adapter("reference").run(b, "agent:researcher", {"topic": "x"}, script=Script({"researcher": [Final({"papers": []})]}),
                                     approvals=ScriptedApprovals(), tool_overrides=OVERRIDES)


def test_policy_that_allows_the_bindings_passes(project):
    project.write("policies/ok.yaml", policy("ok", tools={"deny": ["tool:nothing-here"], "maxSideEffects": "external"}))
    project.edit("agents/researcher/agent.yaml", lambda d: d["spec"].update(policies=["policy:ok"]))
    assert "AS225" not in project.codes()
