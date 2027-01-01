"""The UAPS extension for GitHub Spec Kit."""
import os
import re
import shutil
import subprocess

import pytest
import yaml
from typer.testing import CliRunner

import uaps
from uaps import speckit
from uaps.cli import app


def test_export_writes_a_valid_manifest(tmp_path):
    files = speckit.export(tmp_path / "ext")
    manifest = yaml.safe_load((tmp_path / "ext" / "extension.yml").read_text())
    assert manifest["schema_version"] == "1.0"
    assert manifest["extension"]["id"] == "uaps"
    assert manifest["extension"]["version"] == uaps.__version__
    for cmd in manifest["provides"]["commands"]:
        assert re.fullmatch(r"speckit\.[a-z0-9-]+\.[a-z0-9-]+", cmd["name"])
        assert (tmp_path / "ext" / cmd["file"]).is_file()
    for tpl in manifest["provides"]["templates"]:
        assert (tmp_path / "ext" / tpl["file"]).is_file()
    assert manifest["hooks"]["after_implement"]["command"] == "speckit.uaps.evaluate"
    assert len(files) == 6


def test_export_refuses_a_non_empty_folder(tmp_path):
    (tmp_path / "x").mkdir()
    (tmp_path / "x" / "keep.txt").write_text("mine")
    with pytest.raises(FileExistsError):
        speckit.export(tmp_path / "x")


def test_cli_export(tmp_path):
    res = CliRunner().invoke(app, ["speckit", "export", str(tmp_path / "ext")])
    assert res.exit_code == 0, res.output
    assert "specify extension add --dev" in res.output


@pytest.mark.skipif(os.environ.get("UAPS_TEST_SPECKIT") != "1" or not shutil.which("uvx"),
                    reason="set UAPS_TEST_SPECKIT=1 to install into a real Spec Kit project (downloads specify-cli)")
def test_installs_into_a_spec_kit_project(tmp_path):
    speckit.export(tmp_path / "ext")
    sk = ["uvx", "--from", "git+https://github.com/github/spec-kit.git", "specify"]
    subprocess.run(sk + ["init", "proj", "--integration", "claude", "--non-interactive", "--ignore-agent-tools"], cwd=tmp_path, check=True,
                   capture_output=True, timeout=600)
    subprocess.run(sk + ["extension", "add", "--dev", str(tmp_path / "ext")], cwd=tmp_path / "proj", check=True, capture_output=True, timeout=600)
    assert (tmp_path / "proj" / ".claude" / "skills" / "speckit-uaps-evaluate" / "SKILL.md").is_file()
