"""Install both version-matched public Skills without network or login."""
from __future__ import annotations

import hashlib
from importlib.resources import files
import json
import os
from pathlib import Path
import shutil
import tempfile

from lightx2v import __version__

SKILL_NAME = "lightx2v-canvas"
SKILLS = (SKILL_NAME, "lightx2v-use")
MANIFEST = ".lightx2v-skill.json"


def _bundle_root():
    bundled = files("lightx2v").joinpath("_bundled_skills")
    if bundled.is_dir():
        return bundled
    checkout = Path(__file__).resolve().parents[2]
    if not (checkout / "pyproject.toml").is_file():
        raise ValueError("Missing bundled Skills. Reinstall a complete CLI package.")
    return checkout / "skills"


def _payload(source, prefix=""):
    result = {}
    for entry in sorted(source.iterdir(), key=lambda item: item.name):
        if isinstance(entry, Path) and entry.is_symlink():
            raise ValueError(f"Unexpected symbolic link in bundled Skill: {entry}")
        name = prefix + entry.name
        if entry.is_dir():
            if entry.name != "__pycache__":  # pip may compile the bundled Python helpers
                result.update(_payload(entry, name + "/"))
        elif entry.is_file():
            result[name] = entry.read_bytes()
    return result


def _hashes(payload):
    return {name: hashlib.sha256(data).hexdigest() for name, data in payload.items()}


def _bundles():
    root = _bundle_root()
    index = root.joinpath("bundle.json")
    if not index.is_file() or (isinstance(index, Path) and index.is_symlink()):
        raise ValueError("Missing bundled Skills. Reinstall a complete CLI package.")
    manifest = json.loads(index.read_bytes())
    expected = manifest.get("skills") if isinstance(manifest, dict) else None
    if (not isinstance(expected, dict) or set(expected) != set(SKILLS)
            or manifest.get("source") != "ModelTC/LightX2V-Skills"):
        raise ValueError("Invalid bundled Skills manifest.")
    result = {}
    for name in SKILLS:
        source = root.joinpath(name)
        if not source.is_dir() or (isinstance(source, Path) and source.is_symlink()):
            raise ValueError(f"Missing or invalid bundled Skill: {name}")
        payload = _payload(source)
        if "SKILL.md" not in payload or MANIFEST in payload or _hashes(payload) != expected[name]:
            raise ValueError(f"Bundled Skill is incomplete or modified: {name}")
        result[name] = payload
    return result


def _installed_hashes(target):
    result = {}
    for path in target.rglob("*"):
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise ValueError(f"Unexpected file or symbolic link in installed Skill: {path}")
        if path.is_file() and path != target / MANIFEST:
            result[path.relative_to(target).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def _check_target(target, hashes):
    if target.is_symlink() or (target.exists() and not target.is_dir()):
        raise ValueError(f"Skill destination is not a regular directory: {target}")
    if not target.exists():
        return
    actual = _installed_hashes(target)
    marker = target / MANIFEST
    if marker.is_file():
        try:
            previous = json.loads(marker.read_bytes())
        except ValueError as exc:
            raise ValueError(f"Invalid Skill manifest. Preserve this directory before reinstalling: {target}") from exc
        if not isinstance(previous, dict) or previous.get("skill") != target.name or actual != previous.get("files"):
            raise ValueError(f"Skill has local changes. Preserve/move it before updating: {target}")
    elif actual != hashes:
        raise ValueError(f"Skill has unmanaged content. Preserve/move it before installing: {target}")


def _stage(staged, name, payload, hashes):
    staged.mkdir(parents=True)
    for filename, data in payload.items():
        path = staged / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    (staged / MANIFEST).write_text(json.dumps({
        "skill": name, "cli_version": __version__, "files": hashes,
    }, indent=2) + "\n", encoding="utf-8")


def install_skill(directory=None):
    root = Path(directory or os.environ.get("LIGHTX2V_SKILL_DIR") or
                Path.home() / ".agents" / "skills").expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    # Share the original lock with older CLI versions during a rolling upgrade.
    lock = root / ("." + SKILL_NAME + ".install.lock")
    try:
        lock.mkdir()
    except FileExistsError as exc:
        raise ValueError(f"Another Skill installation is active: {lock}") from exc
    temporary = None
    try:
        payloads = _bundles()
        hashes = {name: _hashes(payload) for name, payload in payloads.items()}
        for name in SKILLS:
            _check_target(root / name, hashes[name])
        temporary = Path(tempfile.mkdtemp(prefix=".lightx2v-skills-", dir=root))
        for name in SKILLS:
            _stage(temporary / name / "skill", name, payloads[name], hashes[name])
        try:
            for name in SKILLS:
                target = root / name
                backup = temporary / name / "previous"
                if target.exists():
                    os.replace(target, backup)
                os.replace(temporary / name / "skill", target)
        except BaseException:  # Even cancellation must not leave a mixed pair.
            failed = []
            for name in reversed(SKILLS):
                staged, backup = temporary / name / "skill", temporary / name / "previous"
                try:
                    if not staged.exists():
                        os.replace(root / name, staged)
                    if backup.exists():
                        os.replace(backup, root / name)
                except OSError:
                    failed.append(name)
            if failed:
                retained, temporary = temporary, None
                raise OSError(f"Cannot restore {', '.join(failed)}. Backup retained at {retained}")
            raise
        results = [{"installed": True, "skill": name, "path": str(root / name),
                    "updated": (temporary / name / "previous").exists()} for name in SKILLS]
        # Keep the original top-level Canvas fields for existing consumers.
        return {**results[0], "cli_version": __version__, "skills": results}
    finally:
        try:
            if temporary is not None:
                shutil.rmtree(temporary)
        finally:
            lock.rmdir()
