import json
from pathlib import Path
import subprocess
import os

import pytest

from lightx2v.cli import skill_install
from lightx2v.cli.main import main


def source_fixture(tmp_path, monkeypatch):
    source = tmp_path / "source"
    (source / "references").mkdir(parents=True)
    (source / "SKILL.md").write_text("---\nname: lightx2v-canvas\ndescription: fixture\n---\nold")
    (source / "references" / "guide.md").write_text("old guide")
    bundles = skill_install._bundles()
    monkeypatch.setattr(skill_install, "_bundles", lambda: {
        **bundles, skill_install.SKILL_NAME: skill_install._payload(source),
    })
    return source


def test_install_and_update_exact_bundle_preserves_unrelated_data(tmp_path, monkeypatch):
    source = source_fixture(tmp_path, monkeypatch)
    root = tmp_path / "agents"
    unrelated = root / "another-skill"
    unrelated.mkdir(parents=True)
    (unrelated / "keep").write_text("preserve")
    login = tmp_path / "auth.json"
    login.write_text("synthetic-auth-not-a-real-key")
    result = skill_install.install_skill(root)
    target = Path(result["path"])
    assert result["installed"] and not result["updated"]
    assert (target / "SKILL.md").read_text() == (source / "SKILL.md").read_text()
    (source / "references" / "guide.md").unlink()
    (source / "SKILL.md").write_text("new skill")
    result = skill_install.install_skill(root)
    assert result["updated"]
    assert (target / "SKILL.md").read_text() == "new skill"
    assert not (target / "references" / "guide.md").exists()
    assert json.loads((target / skill_install.MANIFEST).read_text())["cli_version"]
    assert (unrelated / "keep").read_text() == "preserve"
    assert login.read_text() == "synthetic-auth-not-a-real-key"


def test_modified_skill_is_preserved_on_update(tmp_path, monkeypatch):
    source_fixture(tmp_path, monkeypatch)
    root = tmp_path / "agents"
    skill_install.install_skill(root)
    target = root / skill_install.SKILL_NAME
    (target / "SKILL.md").write_text("user edits")
    with pytest.raises(ValueError, match="local changes"):
        skill_install.install_skill(root)
    assert (target / "SKILL.md").read_text() == "user edits"


def test_unmanaged_and_symlink_destinations_are_not_overwritten(tmp_path, monkeypatch):
    source_fixture(tmp_path, monkeypatch)
    root = tmp_path / "agents"
    target = root / skill_install.SKILL_NAME
    target.mkdir(parents=True)
    (target / "SKILL.md").write_text("unmanaged")
    with pytest.raises(ValueError, match="unmanaged"):
        skill_install.install_skill(root)
    (target / "SKILL.md").unlink()
    target.rmdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    target.symlink_to(elsewhere)
    with pytest.raises(ValueError, match="regular directory"):
        skill_install.install_skill(root)
    assert target.is_symlink()


def test_failed_commit_restores_previous_skill(tmp_path, monkeypatch):
    source = source_fixture(tmp_path, monkeypatch)
    root = tmp_path / "agents"
    skill_install.install_skill(root)
    before = (root / skill_install.SKILL_NAME / "SKILL.md").read_bytes()
    (source / "SKILL.md").write_text("new")
    replace = os.replace
    def fail_install(src, dst):
        if Path(src).name == "skill":
            raise OSError("synthetic failure")
        return replace(src, dst)
    monkeypatch.setattr(skill_install.os, "replace", fail_install)
    with pytest.raises(OSError, match="synthetic failure"):
        skill_install.install_skill(root)
    assert (root / skill_install.SKILL_NAME / "SKILL.md").read_bytes() == before
    assert not (root / ("." + skill_install.SKILL_NAME + ".install.lock")).exists()


def test_cli_install_runs_without_auth_or_network(tmp_path, monkeypatch, capsys):
    source_fixture(tmp_path, monkeypatch)
    monkeypatch.delenv("LIGHTX2V_API_KEY", raising=False)
    assert main(["skill", "install", "--dir", str(tmp_path / "agents"), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["installed"]


def test_install_script_also_syncs_bundled_skill(tmp_path):
    binary = tmp_path / "bin"
    binary.mkdir()
    log = tmp_path / "calls"
    for name, body in {
        "pipx": "echo pipx >> \"$TEST_INSTALL_LOG\"\n",
        "lightx2v": "echo \"$*\" >> \"$TEST_INSTALL_LOG\"\n",
    }.items():
        path = binary / name
        path.write_text("#!/bin/sh\n" + body)
        path.chmod(0o755)
    script = Path(__file__).resolve().parents[1] / "install.sh"
    result = subprocess.run(["bash", str(script)], capture_output=True, text=True,
                            env={**os.environ, "PATH": str(binary) + os.pathsep + os.environ["PATH"],
                                 "PIPX_BIN_DIR": str(binary), "HOME": str(tmp_path),
                                 "TEST_INSTALL_LOG": str(log)})
    assert result.returncode == 0, result.stderr
    assert log.read_text().splitlines() == ["pipx", "--version", "skill install"]


def test_installed_canvas_reference_example_binds_each_image(tmp_path):
    import shlex
    from lightx2v.cli.main import build_parser
    from lightx2v.cli.commands.public_workflow import edit_item

    installed = Path(skill_install.install_skill(tmp_path / "skills")["path"])
    guide = (installed / "SKILL.md").read_text(encoding="utf-8")
    command = next(line for line in guide.splitlines()
                   if line.startswith("lightx2v canvas node create ") and "--from-node" in line)
    args = build_parser().parse_args(shlex.split(command)[1:])
    item = edit_item(args)
    assert item["resolve_prompt_mentions"] is True
    sources = [row["node_id"] for row in item["reference_sources"]]
    assert len(set(sources)) == 2
    prompt = item["text_inputs"]["in-text"]
    for source in sources:
        assert f'@"{source}"' in prompt
    assert guide.index(command) < guide.index("--text-inputs")
