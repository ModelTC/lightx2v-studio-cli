"""The two public Skills form one update. Neither contains a user credential."""
import json
import shutil
from pathlib import Path

import pytest

from lightx2v import __version__
from lightx2v.cli import skill_install
from lightx2v.cli.main import main

CANVAS = 'lightx2v-canvas'
USE = 'lightx2v-use'


def tree(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob('*') if p.is_file()}


def test_cli_pair_and_legacy_json(tmp_path, monkeypatch, capsys):
    root = tmp_path / 'custom'
    monkeypatch.setenv('LIGHTX2V_SKILL_DIR', str(root))
    assert main(['skill', 'install', '--json']) == 0
    reply = json.loads(capsys.readouterr().out)
    assert (root / USE / 'scripts/compare.py').is_file()
    assert reply['skill'] == CANVAS and reply['path'] == str(root / CANVAS)
    assert reply['installed'] and not reply['updated']
    assert [s['skill'] for s in reply['skills']] == [CANVAS, USE]
    for entry in reply['skills']:
        skill = root / entry['skill']
        assert str(skill) == entry['path']
        assert entry['installed'] and not entry['updated']
        assert f"name: {entry['skill']}\n" in (skill / 'SKILL.md').read_text()
        manifest = json.loads((skill / skill_install.MANIFEST).read_text())
        assert manifest['skill'] == entry['skill'] and manifest['cli_version'] == __version__
        assert manifest['files'] == skill_install._installed_hashes(skill)
    assert 'allow_implicit_invocation: true' in (root / USE / 'agents/openai.yaml').read_text()
    assert not (root / USE / 'lightx2v-use.md').exists()
    assert not list(root.rglob('*.pyc'))
    assert main(['skill', 'install', '--dir', str(tmp_path / 'other')]) == 0
    text = capsys.readouterr().out
    assert CANVAS in text and USE in text
    assert all(s['updated'] for s in skill_install.install_skill(root)['skills'])


@pytest.mark.parametrize('name', [CANVAS, USE])
def test_detect_changes_in_either_before_commit(tmp_path, monkeypatch, name):
    skill_install.install_skill(tmp_path)
    (tmp_path / name / 'SKILL.md').write_text('private update')
    before = tree(tmp_path)
    monkeypatch.setattr(skill_install.os, 'replace', lambda *_: pytest.fail('started commit before preflight'))
    with pytest.raises(ValueError, match='local changes'):
        skill_install.install_skill(tmp_path)
    assert tree(tmp_path) == before


def test_second_unmanaged_or_link_never_changes_first(tmp_path):
    root = tmp_path / 'skills'
    use = root / USE
    use.mkdir(parents=True)
    (use / 'keep').write_text('mine')
    with pytest.raises(ValueError, match='unmanaged'):
        skill_install.install_skill(root)
    assert (use / 'keep').read_text() == 'mine' and not (root / CANVAS).exists()
    use.rename(tmp_path / 'external')
    use.symlink_to(tmp_path / 'external', target_is_directory=True)
    with pytest.raises(ValueError, match='regular directory'):
        skill_install.install_skill(root)
    assert use.is_symlink() and not (root / CANVAS).exists()


@pytest.mark.parametrize('existing', [(), (CANVAS,), (CANVAS, USE)])
def test_second_publish_failure_rolls_back_all(tmp_path, monkeypatch, existing):
    root = tmp_path / 'agents'
    for name in existing:
        path = root / name
        path.mkdir(parents=True)
        content = b'previous version'
        (path / 'SKILL.md').write_bytes(content)
        (path / skill_install.MANIFEST).write_text(json.dumps({
            'skill': name, 'cli_version': '0.3.6', 'files': skill_install._hashes({'SKILL.md': content})}))
    before = tree(root)
    replace = skill_install.os.replace

    def fail_second(src, dst):
        if Path(dst) == root / USE and Path(src).name == 'skill':
            raise OSError('second install failed')
        replace(src, dst)

    monkeypatch.setattr(skill_install.os, 'replace', fail_second)
    with pytest.raises(OSError, match='second install failed'):
        skill_install.install_skill(root)
    assert tree(root) == before
    assert {p.name for p in root.iterdir()} == set(existing)


def test_old_lock_blocks_both(tmp_path):
    lock = tmp_path / ('.' + CANVAS + '.install.lock')
    lock.mkdir()
    with pytest.raises(ValueError, match='active'):
        skill_install.install_skill(tmp_path)
    assert list(tmp_path.iterdir()) == [lock]


def test_rollback_problem_retains_backup_and_restores_other_skill(tmp_path, monkeypatch):
    root = tmp_path / 'skills'
    skill_install.install_skill(root)
    before = tree(root / USE)
    canvas = tree(root / CANVAS)
    replace = skill_install.os.replace

    def fail_second_and_its_rollback(src, dst):
        if dst == root / USE:
            raise OSError('simulated filesystem problem')
        replace(src, dst)

    monkeypatch.setattr(skill_install.os, 'replace', fail_second_and_its_rollback)
    with pytest.raises(OSError, match='retained at') as info:
        skill_install.install_skill(root)
    retained = Path(str(info.value).split('retained at ')[1])
    assert tree(retained / USE / 'previous') == before
    assert tree(root / CANVAS) == canvas
    assert not (root / ('.' + CANVAS + '.install.lock')).exists()


@pytest.mark.parametrize('case', ['missing', 'modified', 'symlink', 'index', 'other-source'])
def test_incomplete_bundle_refuses_sync(tmp_path, monkeypatch, case):
    bundle = tmp_path / 'package'
    shutil.copytree(skill_install._bundle_root(), bundle)
    target = bundle / USE / 'scripts/compare.py'
    if case == 'missing':
        target.unlink()
    elif case == 'modified':
        target.write_text('# changed')
    elif case == 'symlink':
        original = target.rename(tmp_path / 'original')
        target.symlink_to(original)
    elif case == 'index':
        (bundle / 'bundle.json').write_text('{}')
    else:
        index = bundle / 'bundle.json'
        index.write_text(json.dumps({**json.loads(index.read_text()), 'source': 'other'}))
    monkeypatch.setattr(skill_install, '_bundle_root', lambda: bundle)
    with pytest.raises(ValueError):
        skill_install.install_skill(tmp_path / 'destination')
    assert not list((tmp_path / 'destination').iterdir())


def test_marker_from_different_skill_cannot_authorize_overwrite(tmp_path, capsys):
    skill_install.install_skill(tmp_path)
    marker = tmp_path / USE / skill_install.MANIFEST
    original = json.loads(marker.read_text())
    marker.write_text(json.dumps({**original, 'skill': CANVAS}))
    before = tree(tmp_path)
    assert main(['skill', 'install', '--dir', str(tmp_path), '--json']) == 1
    failure = json.loads(capsys.readouterr().out)
    assert failure['error'] == 'skill_install_failed' and USE in failure['message']
    assert tree(tmp_path) == before
