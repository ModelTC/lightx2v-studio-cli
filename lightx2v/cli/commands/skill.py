from __future__ import annotations

import argparse
import json
import sys

from lightx2v.cli.skill_install import install_skill


def add_parser(subparsers):
    parser = subparsers.add_parser("skill", help="Install the CLI's version-matched Agent Skills")
    commands = parser.add_subparsers(dest="skill_command", required=True)
    install = commands.add_parser("install", help="Install/update lightx2v-use and lightx2v-canvas offline")
    install.add_argument("--dir", help="Agent skills root (default: ~/.agents/skills)")
    install.add_argument("--json", action="store_true")
    install.set_defaults(handler=handle)


def handle(args):
    try:
        result = install_skill(args.dir)
    except (OSError, ValueError) as exc:
        if args.json:
            print(json.dumps({"ok": False, "error": "skill_install_failed", "message": str(exc)}))
        else:
            print(f"Skill installation failed: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result))
    else:
        for entry in result["skills"]:
            print(f"Installed {entry['skill']} for CLI {result['cli_version']}: {entry['path']}")
    return 0
