from __future__ import annotations

import argparse
import json
import sys

from lightx2v.cli.client import ApiError, LightX2VClient
from lightx2v.cli.config import resolve_config


def add_parser(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("models", help="List available models")
    parser.add_argument("--json", action="store_true", help="Output raw JSON")
    parser.add_argument("--task", help="Read live model specifications for this task")
    parser.add_argument("--model-cls", help="Filter specifications by model (requires --task)")
    parser.add_argument("--stage", help="Filter specifications by stage (requires --task)")
    parser.set_defaults(handler=handle)


def handle(args: argparse.Namespace) -> int:
    if (args.model_cls or args.stage) and not args.task:
        error={"ok":False,"code":"invalid_arguments","message":"--model-cls and --stage require --task"}
        if args.json:print(json.dumps(error))
        else:print(error['message'],file=sys.stderr)
        return 2
    try:
        config = resolve_config()
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    try:
        with LightX2VClient(config, json_mode=args.json) as client:
            data = client.model_specs(args.task,model_cls=args.model_cls,stage=args.stage) if args.task else client.list_models()
    except ApiError as exc:
        if args.json:print(json.dumps({"ok":False,"http_status":exc.status_code,"error":getattr(exc,'payload',None) or exc.message},ensure_ascii=False))
        else:print(f"Error [{exc.status_code}]: {exc.message}", file=sys.stderr)
        return 1

    if args.json or args.task:
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return 0

    models = data.get("models", [])
    if not models:
        print("No models found.")
        return 0

    headers = ("task", "model_cls", "stage", "supported_plans")
    rows = [
        (
            m.get("task", ""),
            m.get("model_cls", ""),
            m.get("stage", ""),
            ",".join(m.get("supported_plans", [])),
        )
        for m in models
    ]
    widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))

    fmt = "  ".join(f"{{:{w}}}" for w in widths)
    print(fmt.format(*headers))
    print(fmt.format(*("-" * w for w in widths)))
    for row in rows:
        print(fmt.format(*row))
    return 0
