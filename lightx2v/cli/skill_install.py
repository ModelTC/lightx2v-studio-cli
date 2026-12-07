"""Install the version-matched, bundled public Skill without touching login data."""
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
MANIFEST = ".lightx2v-skill.json"


def skill_source():
    bundled = files("lightx2v").joinpath("_bundled_skills", SKILL_NAME)
    if bundled.joinpath("SKILL.md").is_file():
        return bundled
    source = Path(__file__).resolve().parents[2] / "skills" / SKILL_NAME
    if source.joinpath("SKILL.md").is_file():
        return source
    raise ValueError("This CLI package is missing its bundled Skill; reinstall a complete package.")


def _payload(source, prefix=""):
    result = {}
    for entry in sorted(source.iterdir(), key=lambda item: item.name):
        name = prefix + entry.name
        if entry.is_dir():
            result.update(_payload(entry, name + "/"))
        elif entry.is_file():
            result[name] = entry.read_bytes()
    return result


def _hashes(payload):
    return {name: hashlib.sha256(data).hexdigest() for name, data in payload.items()}


def _installed_hashes(target):
    result = {}
    for path in target.rglob("*"):
        if path.is_symlink():
            raise ValueError("The installed Skill contains a symbolic link; preserve it before reinstalling.")
        if path.is_file() and path.relative_to(target).as_posix() != MANIFEST:
            result[path.relative_to(target).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def install_skill(directory=None):
    root = Path(directory or os.environ.get("LIGHTX2V_SKILL_DIR") or
                Path.home() / ".agents" / "skills").expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    target = root / SKILL_NAME
    lock = root / ("." + SKILL_NAME + ".install.lock")
    try:
        lock.mkdir()
    except FileExistsError as exc:
        raise ValueError(f"Another Skill installation is active: {lock}") from exc
    temporary = None
    preserve_temporary = False
    try:
        payload = _payload(skill_source())
        if "SKILL.md" not in payload:
            raise ValueError("The bundled Skill is incomplete.")
        hashes = _hashes(payload)
        if target.is_symlink() or (target.exists() and not target.is_dir()):
            raise ValueError(f"Skill destination is not a regular directory: {target}")
        if target.exists():
            actual = _installed_hashes(target)
            marker = target / MANIFEST
            if marker.is_file():
                try:
                    previous = json.loads(marker.read_text(encoding="utf-8"))
                except (ValueError, UnicodeError) as exc:
                    raise ValueError("Installed Skill manifest is invalid; preserve the directory before reinstalling.") from exc
                if not isinstance(previous, dict) or actual != previous.get("files"):
                    raise ValueError("Installed Skill has local changes; preserve/move that directory before updating.")
            elif actual != hashes:
                raise ValueError("Skill destination has unmanaged content; preserve/move it before installing.")
        temporary = Path(tempfile.mkdtemp(prefix="." + SKILL_NAME + "-", dir=root))
        staged, backup = temporary / "skill", temporary / "previous"
        staged.mkdir()
        for name, data in payload.items():
            path = staged / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        (staged / MANIFEST).write_text(json.dumps({
            "skill": SKILL_NAME, "cli_version": __version__, "files": hashes,
        }, indent=2) + "\n", encoding="utf-8")
        existed = target.exists()
        if existed:
            os.replace(target, backup)
        try:
            os.replace(staged, target)
        except OSError:
            if existed:
                try:
                    os.replace(backup, target)
                except OSError as exc:
                    preserve_temporary = True
                    raise OSError(f"Cannot restore previous Skill; backup retained at {backup}") from exc
            raise
        return {"installed": True, "skill": SKILL_NAME, "cli_version": __version__,
                "path": str(target), "updated": existed}
    finally:
        if temporary is not None and not preserve_temporary:
            shutil.rmtree(temporary)
        lock.rmdir()
