"""The Deployment kind and `uaps deploy render`."""
import yaml

import uaps
from uaps.deploy import render


def _diag(report, code):
    return [d for d in report.diagnostics if d.code == code]


def test_example_deployment_renders_compose_and_kubernetes(project, tmp_path):
    b = uaps.load_project(project.root)
    assert "service" in b.deployments
    res = render(b, "service", tmp_path / "out", build=False)
    assert sorted(p.name for p in res.files) == ["docker-compose.yaml", "kubernetes.yaml"]
    assert res.secrets == ["ANTHROPIC_API_KEY", "OPENAI_API_KEY"]

    compose = yaml.safe_load((tmp_path / "out/docker-compose.yaml").read_text())
    svc = compose["services"]["service"]
    assert svc["command"][:1] == ["serve"] and "--yes" not in svc["command"]
    assert svc["environment"]["UAPS_PUBLIC_URL"] == "https://research.example.com"
    assert svc["environment"]["OPENAI_API_KEY"] is None  # passed through, never written
    assert svc["deploy"]["replicas"] == 2

    dep, service = list(yaml.safe_load_all((tmp_path / "out/kubernetes.yaml").read_text()))
    assert dep["kind"] == "Deployment" and service["kind"] == "Service"
    assert dep["metadata"]["namespace"] == "research"
    c = dep["spec"]["template"]["spec"]["containers"][0]
    refs = {e["name"]: e["valueFrom"]["secretKeyRef"]["name"] for e in c["env"] if "valueFrom" in e}
    assert refs == {"ANTHROPIC_API_KEY": "service-secrets", "OPENAI_API_KEY": "service-secrets"}
    assert c["resources"]["requests"] == {"cpu": "500m", "memory": "512Mi"}
    assert c["readinessProbe"]["httpGet"]["path"] == "/healthz"
    text = (tmp_path / "out/kubernetes.yaml").read_text()
    assert "kubectl create secret generic service-secrets -n research" in text


def test_render_builds_the_target(project, tmp_path):
    project.edit("deployment/service.yaml", lambda d: d["spec"].update(target="reference", platforms=["docker-compose"]))
    b = uaps.load_project(project.root)
    res = render(b, "service", tmp_path / "out")
    assert (res.build_dir / "Dockerfile").is_file() and (res.build_dir / "app.py").is_file()
    assert "USER 10001" in (res.build_dir / "Dockerfile").read_text()
    compose = yaml.safe_load((tmp_path / "out/docker-compose.yaml").read_text())
    assert (tmp_path / "out" / compose["services"]["service"]["build"]["context"]).resolve() == res.build_dir.resolve()


def test_validator_checks_deployments(project):
    project.edit("deployment/service.yaml", lambda d: d["spec"].update(environment="prod", approvals="approve-all", target="crewai"))
    r = uaps.validate(uaps.load_project(project.root))
    assert _diag(r, "AS228") and _diag(r, "AS229")
    assert any(d.code == "AS703" and "deployment" in str(d.file) for d in r.diagnostics)


def test_build_includes_agent_cards(project, tmp_path):
    project.edit("agents/writer/agent.yaml", lambda d: d["spec"].update(a2a={"expose": True}))
    from uaps.adapters import get_adapter

    res = get_adapter("reference").build(uaps.load_project(project.root), tmp_path / "b")
    import json

    card = json.loads((tmp_path / "b/agent-cards/writer.json").read_text())
    assert card["supportedInterfaces"][0]["url"] == "${UAPS_PUBLIC_URL}/a2a/writer"
    assert "serve" in (tmp_path / "b/app.py").read_text()
