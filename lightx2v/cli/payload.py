from __future__ import annotations

import argparse
from typing import Any


def parse_shape(value: str) -> list[int]:
    parts = [p.strip() for p in value.split(",")]
    if len(parts) != 2:
        raise ValueError("--shape must be HEIGHT,WIDTH e.g. 720,1280")
    return [int(parts[0]), int(parts[1])]


def apply_convenience_flags(body: dict[str, Any], args: argparse.Namespace) -> None:
    if getattr(args, "shape", None):
        body["custom_shape"] = parse_shape(args.shape)
    if getattr(args, "resolution_level", None):
        body["resolution_level"] = args.resolution_level
    if getattr(args, "aspect_ratio", None):
        body["aspect_ratio"] = args.aspect_ratio
    if getattr(args, "vsr_preset", None):
        body["vsr_preset"] = args.vsr_preset
    if getattr(args, "vsr_input_slot", None):
        body["vsr_input_slot"] = args.vsr_input_slot
    if getattr(args, "duration", None) is not None:
        task = body.get("task", "")
        if task in ("t2av", "i2av", "ref2av"):
            duration = float(args.duration)
            if not duration.is_integer():
                raise ValueError("--duration must be a whole number of seconds for video generation")
            body["video_duration_seconds"] = int(duration)
        elif task == "s2v":
            meta = dict(body.get("input_meta") or {})
            meta["audio_seconds"] = float(args.duration)
            body["input_meta"] = meta
        else:
            raise ValueError(f"--duration is not supported for task {task!r}")


def add_run_convenience_flags(parser: argparse.ArgumentParser, *, include_restoration=True) -> None:
    parser.add_argument("--shape", help="Output shape as HEIGHT,WIDTH (custom_shape)")
    parser.add_argument(
        "--resolution-level",
        help="Model resolution tier, e.g. 544p, 768p, 720p, or 1080p",
    )
    parser.add_argument("--aspect-ratio", help="Aspect ratio e.g. 16:9")
    parser.add_argument("--duration", type=float, help="Video duration in whole seconds; s2v audio duration may be fractional")
    if not include_restoration:
        return
    parser.add_argument("--vsr-preset", help="VSR preset e.g. 1080_standard")
    parser.add_argument("--vsr-input-slot", choices=["video", "image"], help="VSR input slot")
