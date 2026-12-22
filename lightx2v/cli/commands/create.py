"""Resolve image/video shortcuts against the live Studio catalog."""
import mimetypes
from collections import defaultdict

from lightx2v.cli.media import file_to_base64_input, probe_local_media
from lightx2v.cli.payload import apply_convenience_flags


def add_arguments(parser, command):
    parser.add_argument("--model", help="Exact model_cls (otherwise use Studio defaults)")
    if command == "image":
        parser.add_argument("--image", action="append", help="Reference image, repeatable")
    else:
        parser.add_argument("--first-frame")
        parser.add_argument("--last-frame")
        parser.add_argument("--reference", action="append", help="Reference image, video or audio")
    parser.set_defaults(image=None, video=None, audio=None, input=None)


def route(args):
    if args.command == "image":
        return ("i2i" if args.image else "t2i"), {"input_image": args.image or []}
    if args.reference:
        if args.first_frame or args.last_frame:
            raise ValueError("Choose --reference or --first-frame/--last-frame, not both")
        slots = defaultdict(list)
        for path in args.reference:
            kind = (mimetypes.guess_type(path)[0] or "").split("/")[0]
            if kind not in ("image", "video", "audio"):
                raise ValueError(f"Unsupported reference file: {path}")
            slots["input_" + kind].append(path)
        return "ref2av", slots
    frames = {slot: [path] for slot, path in (
        ("input_image", args.first_frame), ("input_last_frame", args.last_frame)
    ) if path}
    return ("i2av" if frames else "t2av"), frames


def build_body(client, args):
    task, slots = route(args)
    catalog = client.list_models()
    tasks = [task]
    if task == "t2av":
        tasks.append("t2v")
    elif task == "i2av" and args.first_frame:
        tasks.append("flf2v" if args.last_frame else "i2v")

    for task in tasks:
        candidates = [r for r in catalog["models"] if r["task"] == task]
        if not candidates:
            continue
        model = args.model or catalog.get("default_model_cls", {}).get(task)
        row = next((r for r in candidates if r["model_cls"] == model), None)
        if row:
            break
        if not args.model:
            raise ValueError(f"Choose --model for {task}: " + ", ".join(r["model_cls"] for r in candidates))
    else:
        raise ValueError(f"No available model for {', '.join(tasks)}" + (f": {args.model}" if args.model else ""))
    specs = client.model_specs(task, model_cls=model, stage=row["stage"])["specs"]
    spec = next((s for s in specs if s["model_cls"] == model and s["task"] == task
                 and s["stage"] == row["stage"]), None)
    if not spec:
        raise ValueError(f"Missing Studio specification for {task}/{model}")
    params = spec["parameters"]
    body = {k: v["default"] for k, v in params.items() if v.get("default") is not None}
    body.update(task=task, model_cls=model, stage=row["stage"])
    overrides = {"task": task}
    apply_convenience_flags(overrides, args)
    for key in overrides.keys() - {"task"}:
        if key not in params:
            raise ValueError(f"{model} does not support {key}")
        options = params[key].get("options")
        if options and overrides[key] not in options:
            raise ValueError(f"Invalid {key}, choose from {options}")
        if key == "video_duration_seconds":
            seconds = overrides[key]
            if seconds < params[key].get("minimum", 1) or seconds > params[key].get("maximum", seconds):
                raise ValueError(f"Unsupported video duration for {model}")
    body.update(overrides)
    if args.prompt and args.prompt.strip():
        body["prompt"] = args.prompt
    for key, field in params.items():
        if field.get("required") and key not in body:
            raise ValueError(f"Missing {key} for {model}")
    inputs = spec.get("inputs", {})
    if any(len(slots.get(key, [])) < (field.get("minimum") or int(bool(field.get("required"))))
           for key, field in inputs.items()):
        raise ValueError(f"Missing required media for {model}, check --first-frame")
    policy = spec.get("input_policy") or {}
    maximum = policy.get("maximum_total_items")
    if maximum and sum(map(len, slots.values())) > maximum:
        raise ValueError(f"{model} allows at most {maximum} references")
    for group in policy.get("required_any", []):
        if not any(slots.get(key) for key in group):
            raise ValueError("Required media: " + " or ".join(group))
    meta = {}
    for key, paths in slots.items():
        if not paths:
            continue
        field = inputs.get(key)
        if not field or len(paths) > (field.get("maximum") or (len(paths) if field.get("multiple") else 1)):
            raise ValueError(f"Unsupported {key} count for {model}")
        values = [file_to_base64_input(path) for path in paths]
        body[key] = values if field.get("multiple") else values[0]
        if args.quote:
            kind = key.removeprefix("input_")
            probes = [probe_local_media(p, "image" if kind == "last_frame" else kind) for p in paths]
            if kind == "audio":
                meta["audio_seconds"] = sum(p["duration_seconds"] for p in probes)
            elif field.get("multiple"):
                meta[kind + "s"] = probes
            else:
                meta[kind] = probes[0]
    if meta:
        body["input_meta"] = meta
    return body
