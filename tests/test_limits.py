"""maxTokensPerRun and permissions.network, enforced by the UAPS runtime."""
import pytest

import uaps
from uaps.adapters import get_adapter
from uaps.runtime import Call, Final, LimitExceeded, Script, ScriptedApprovals
from uaps.runtime.tools import host_allowed

OVERRIDES = {"mcp:arxiv/search_papers": lambda query: [{"title": "T"}], "mcp:arxiv/read_paper": lambda id: "body"}

HTTP_TOOL = {
    "apiVersion": "uaps.imbibe.ai/v1alpha1", "kind": "Tool", "metadata": {"name": "weather"},
    "spec": {"description": "Weather for a city.", "sideEffects": "read",
             "input": {"type": "object", "required": ["city"], "properties": {"city": {"type": "string"}}},
             "implementation": {"http": {"method": "GET", "url": "https://api.weather.example/v1/{city}"}}},
}


def _bind_weather(project, allow):
    project.write("tools/weather.yaml", HTTP_TOOL)

    def fn(d):
        d["spec"]["tools"].append("tool:weather")
        d["spec"]["permissions"]["network"] = {"allow": allow}
    project.edit("agents/researcher/agent.yaml", fn)


@pytest.mark.parametrize("host,allow,ok", [
    ("api.weather.example", ["api.weather.example"], True),
    ("api.weather.example", ["*.weather.example"], True),
    ("weather.example", ["*.weather.example"], True),
    ("evil-weather.example", ["*.weather.example"], False),
    ("api.weather.example", [], False),
    ("API.Weather.Example.", ["api.weather.example"], True),
    ("anything.example", ["*"], True),
])
def test_host_allowed(host, allow, ok):
    assert host_allowed(host, allow) is ok


def test_validator_warns_when_an_http_tool_host_is_not_allowed(project):
    _bind_weather(project, [])
    assert "AS223" in project.codes()
    _bind_weather(project, ["api.weather.example"])
    assert "AS223" not in project.codes()


def test_http_tool_outside_the_allow_list_is_refused_without_a_request(project):
    _bind_weather(project, [])
    b = uaps.load_project(project.root)

    def researcher(run):
        if run.turn == 0:
            return Call("tool:weather", {"city": "Pune"})
        return Final({"papers": []})

    res = get_adapter("reference").run(b, "agent:researcher", {"topic": "x"}, script=Script({"researcher": researcher}),
                                       approvals=ScriptedApprovals(), tool_overrides=OVERRIDES)
    errors = res.trace.of("tool.error")
    assert errors and errors[0].data["code"] == "NETWORK_DENIED"


def test_max_tokens_per_run_stops_the_run(project):
    project.edit("agents/researcher/agent.yaml", lambda d: d["spec"]["permissions"]["limits"].update(maxTokensPerRun=250))
    b = uaps.load_project(project.root)
    script = Script({"researcher": [Call("tool:citation-formatter", {"title": "T", "authors": ["A"], "year": 2024}),
                                    Final({"papers": []})]}, usage=(100, 50))
    with pytest.raises(LimitExceeded, match="maxTokensPerRun=250"):
        get_adapter("reference").run(b, "agent:researcher", {"topic": "x"}, script=script, approvals=ScriptedApprovals(), tool_overrides=OVERRIDES)


def test_usage_under_the_limit_is_recorded(project):
    b = uaps.load_project(project.root)
    script = Script({"researcher": [Final({"papers": []})]}, usage=(70, 30))
    res = get_adapter("reference").run(b, "agent:researcher", {"topic": "x"}, script=script, approvals=ScriptedApprovals(), tool_overrides=OVERRIDES)
    assert (res.trace.usage.input_tokens, res.trace.usage.output_tokens) == (70, 30)
