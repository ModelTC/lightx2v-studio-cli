from __future__ import annotations

import argparse
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from uuid import uuid4
from pathlib import Path
from typing import Any

import httpx

from lightx2v.cli.client import ApiError, LightX2VClient
from lightx2v.cli.common_args import add_json_flag, add_quiet_flag
from lightx2v.cli.config import resolve_config
from lightx2v.cli.console import CliConsole, Spinner
from lightx2v.cli.json_util import load_json_arg
from lightx2v.cli.media import file_to_base64_input, build_quote_body
from lightx2v.cli.output import default_output_path, infer_output_name
from lightx2v.cli.payload import add_run_convenience_flags, apply_convenience_flags


def add_parser(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("run", help="Submit a task, poll until done, and download the result")
    parser.add_argument("target", help="Task and model in the form task/model_cls, e.g. t2i/Qwen-Image-2512")
    parser.add_argument("--input", help="Additional submit body fields as JSON or @file.json")
    parser.add_argument("--prompt", help="Prompt text (merged into submit body)")
    parser.add_argument("--image", help="Local image path (sets input_image as base64)")
    parser.add_argument("--video", help="Local video path (sets input_video as base64)")
    parser.add_argument("--audio", help="Local audio path (sets input_audio as base64)")
    add_run_convenience_flags(parser)
    parser.add_argument("--target-language", help="Dubbing target language codes, separated by commas")
    parser.add_argument("--source-language", help="Dubbing source language code (default: auto)")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("-o", "--output", help="Output file path for a single task")
    output.add_argument("--output-dir", help="Directory for dubbing output files")
    parser.add_argument("--idempotency-key", help="Reuse a Seed Audio submission key after a connection failure")
    parser.add_argument("--quote", action="store_true", help="Call billing/quote before submit")
    parser.add_argument("--poll-interval", type=float, default=2.0, help="Seconds between status polls (default: 2)")
    parser.add_argument("--timeout", type=float, default=600.0, help="Max seconds to wait for completion (default: 600)")
    parser.add_argument("--no-download", action="store_true", help="Only print result URL, do not download")
    parser.add_argument("--no-spinner", action="store_true", help="Disable polling spinner")
    add_json_flag(parser)
    add_quiet_flag(parser)
    parser.set_defaults(handler=handle)


def parse_target(target: str) -> tuple[str, str]:
    if "/" not in target:
        raise ValueError(f"Invalid target {target!r}; expected task/model_cls")
    task, model_cls = target.split("/", 1)
    task = task.strip()
    model_cls = model_cls.strip()
    if not task or not model_cls:
        raise ValueError(f"Invalid target {target!r}; expected task/model_cls")
    return task, model_cls


def build_submit_body(args: argparse.Namespace) -> dict[str, Any]:
    task, model_cls = parse_target(args.target)
    body: dict[str, Any] = {
        "task": task,
        "model_cls": model_cls,
        "stage": "single_stage",
    }

    if args.input:
        body.update(load_json_arg(args.input))

    apply_convenience_flags(body, args)

    if args.prompt:
        body["prompt"] = args.prompt
    if args.image:
        body["input_image"] = file_to_base64_input(args.image)
    if args.video:
        body["input_video"] = file_to_base64_input(args.video)
    if args.audio:
        body["input_audio"] = file_to_base64_input(args.audio)

    # Required parameters depend on the resolved server model specification.
    # Restoration and optional-prompt models must not need a dummy prompt.

    return body


def _dubbing_targets(args: argparse.Namespace, body: dict) -> list[str]:
    raw = args.target_language
    if raw is None and args.source_language is None and args.output_dir is None:
        return []
    if body["task"] != "dub":
        raise ValueError("Dubbing language flags and --output-dir are only supported for dub")
    if args.source_language is not None:
        body["source_language"] = args.source_language.strip().lower()
    if raw is None:
        raw = body.get("target_language")
        if args.output_dir is None and raw is None:
            return []
    elif "target_language" in body:
        raise ValueError("Pass target_language in --input or use --target-language")
    if not isinstance(raw, str):
        raise ValueError("Provide a target language code")
    codes = [code.strip().lower() for code in raw.split(",")]
    if len(codes) > 64 or not all(re.fullmatch(r"[a-z]{2,3}(?:-[a-z0-9]+)*", code) for code in codes):
        raise ValueError("Provide 1 to 64 valid target language codes separated by commas")
    languages = list(dict.fromkeys(codes))
    if len(languages) > 1 and args.output:
        raise ValueError("Use --output-dir for multiple target languages")
    body["target_language"] = languages[0]
    return languages


def _validate_dubbing_targets(client: LightX2VClient, body: dict, languages: list[str]) -> None:
    definitions = client.model_specs("dub", model_cls=body["model_cls"], stage=body["stage"])
    specifications = definitions.get("specs", [])
    options = specifications[0].get("parameters", {}).get("target_language", {}).get("options") if specifications else None
    if not options:
        raise ValueError("The server did not provide target languages for this dubbing model")
    unsupported = [language for language in languages if language not in options]
    if unsupported:
        raise ValueError("Unsupported target languages: " + ", ".join(unsupported))


_FAILURE_STATUSES = {"FAILED", "CANCEL", "CANCELLED", "CANCELED", "REJECT", "REJECTED"}


def _wait_for_task(client: LightX2VClient, task_id: str, args: argparse.Namespace,
                   console: CliConsole | None = None) -> dict | None:
    deadline = time.monotonic() + args.timeout
    while time.monotonic() < deadline:
        if console is not None and not args.json and not args.quiet and not args.no_spinner:
            with Spinner("Waiting for task"):
                data = client.query(task_id)
        else:
            data = client.query(task_id)
        status = data.get("status")
        if console is not None:
            console.event("status", status=status, task_id=task_id)
            if not args.json and not args.quiet:
                print(f"status: {status}", flush=True)
        if status == "SUCCEED" or status in _FAILURE_STATUSES:
            return data
        time.sleep(max(args.poll_interval, 0.05))
    return None


def _dubbing_output_path(args: argparse.Namespace, language: str) -> Path:
    source = Path(args.video).stem if args.video else "output"
    return Path(args.output_dir or ".") / f"{source}-{language}.mp4"


def _batch_error(exc: Exception) -> dict:
    if isinstance(exc, ApiError):
        return {"status_code": exc.status_code, "message": exc.message}
    if isinstance(exc, httpx.TransportError):
        return {"message": "Connection failed. Check the task history before retrying."}
    return {"message": str(exc)}


def _run_dubbing_batch(client: LightX2VClient, args: argparse.Namespace, console: CliConsole,
                       body: dict, languages: list[str], quote_body: dict | None) -> int:
    result = {language: {"target_language": language} for language in languages}

    def finish(task_id: str, language: str) -> dict:
        final = _wait_for_task(client, task_id, args)
        if final is None:
            return {"status": "WAIT_TIMEOUT", "error": {"message": "Timed out waiting for task completion"}}
        if final.get("status") != "SUCCEED":
            return {"status": final.get("status"), "error": {"message": final.get("fail_msg") or "Task failed"}}
        name = infer_output_name("dub")
        url = client.result_url(task_id, name).get("url")
        if not url:
            raise ValueError("result_url response missing url")
        outcome = {"status": "SUCCEED", "url": url, "name": name}
        if not args.no_download:
            destination = _dubbing_output_path(args, language)
            content = client.download(url)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(content)
            outcome["saved"] = str(destination.resolve())
        return outcome

    if quote_body is not None:
        for language in languages:
            quote = client.quote({**quote_body, "target_language": language})
            credits = quote.get("quoted_credits")
            console.event("quote", target_language=language, quoted_credits=credits)
            if not args.json:
                console.println(f"{language}: quoted_credits {credits}")

    with ThreadPoolExecutor(max_workers=min(8, len(languages))) as executor:
        submissions = {
            executor.submit(client.submit, {**body, "target_language": language}): language
            for language in languages
        }
        for future in as_completed(submissions):
            language = submissions[future]
            item = result[language]
            try:
                submission = future.result()
                task_id = submission.get("task_id")
                if not task_id:
                    raise ValueError("submit response missing task_id; check the task history before retrying")
                item.update(task_id=task_id, quoted_credits=submission.get("quoted_credits"))
                console.event("submit", **item)
                if not args.json:
                    console.println(f"{language}: task_id {task_id}")
            except (ApiError, httpx.HTTPError, ValueError) as exc:
                status = "NOT_ACCEPTED" if isinstance(exc, ApiError) and exc.status_code < 500 else "SUBMISSION_UNKNOWN"
                item.update(status=status, error=_batch_error(exc))
                console.event("submission_error", **item)
                if not args.json:
                    console.println(f"{language}: {status} — {item['error']['message']}")

        completions = {
            executor.submit(finish, item["task_id"], language): language
            for language, item in result.items() if "task_id" in item
        }
        for future in as_completed(completions):
            item = result[completions[future]]
            try:
                item.update(future.result())
            except (ApiError, httpx.HTTPError, OSError, ValueError) as exc:
                item.update(status="RESULT_UNAVAILABLE", error=_batch_error(exc))
            if not args.json:
                summary = item.get("saved") or item.get("url") or item["error"]["message"]
                console.println(f"{item['target_language']}: {item['status']} — {summary}")

    success = all(item.get("status") == "SUCCEED" for item in result.values())
    console.finish(success=success, result={"items": list(result.values())})
    return 0 if success else 1


def handle(args: argparse.Namespace) -> int:
    console = CliConsole(json_mode=args.json, quiet=args.quiet)
    try:
        config = resolve_config()
        body = build_submit_body(args)
        languages = _dubbing_targets(args, body)
        quote_body = build_quote_body(body,args) if args.quote else None
        # input_meta describes a quote; submission validates the actual media.
        body.pop('input_meta',None)
    except Exception as exc:
        if args.json:
            print(json.dumps({"type": "error", "message": str(exc)}, ensure_ascii=False))
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 1

    task = body["task"]
    try:
        with LightX2VClient(config, notify_updates=not args.quiet, json_mode=args.json) as client:
            if languages:
                _validate_dubbing_targets(client, body, languages)
            if len(languages) > 1:
                return _run_dubbing_batch(client, args, console, body, languages, quote_body)
            if args.quote:
                quote = client.quote(quote_body)
                credits = quote.get("quoted_credits")
                if quote.get("metered"):
                    reserved = quote["reserve_credits"]
                    rate = quote["credits_per_minute"]
                    console.event("quote", reserve_credits=reserved, credits_per_minute=rate)
                    console.println(f"reserve_credits: {reserved} (actual duration billed at {rate} credits/min)")
                else:
                    console.event("quote", quoted_credits=credits)
                    console.println(f"quoted_credits: {credits}")

            if task == "t2a":
                key = args.idempotency_key or uuid4().hex
                console.event("submission_key", idempotency_key=key)
                console.println(f"idempotency_key: {key}")
                submit = client.submit(body, idempotency_key=key)
            else:
                submit = client.submit(body)
            task_id = submit.get("task_id")
            quoted = submit.get("quoted_credits")
            if not task_id:
                console.println("Error: submit response missing task_id")
                return 1
            console.event("submit", task_id=task_id, quoted_credits=quoted)
            console.println(f"task_id: {task_id}")
            if quoted is not None:
                label = "reserve_credits" if task == "t2a" else "quoted_credits"
                console.println(f"{label}: {quoted}")

            final = _wait_for_task(client, task_id, args, console)
            if final is None:
                console.println("Error: timed out waiting for task completion")
                return 1
            if final.get("status") != "SUCCEED":
                if args.json:
                    console.finish(success=False, result=final)
                else:
                    print(json.dumps(final, indent=2, ensure_ascii=False))
                return 1

            output_name = infer_output_name(task, body)
            result = client.result_url(task_id, output_name)
            url = result.get("url")
            if not url:
                console.println("Error: result_url response missing url")
                return 1
            console.event("result_url", url=url, name=output_name)
            console.println(f"result_url: {url}")

            outcome: dict[str, Any] = {
                "task_id": task_id,
                "status": "SUCCEED",
                "url": url,
                "name": output_name,
            }

            if args.no_download:
                console.finish(success=True, result=outcome)
                if not args.json:
                    print(json.dumps(outcome, indent=2, ensure_ascii=False))
                return 0

            output_path = _dubbing_output_path(args, languages[0]) if args.output_dir else args.output or default_output_path(task, body)
            if output_path:
                content = client.download(url)
                out = Path(output_path)
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(content)
                saved = str(out.resolve())
                outcome["saved"] = saved
                console.event("saved", path=saved)
                console.println(f"saved: {saved}")

            console.finish(success=True, result=outcome)
            return 0
    except ApiError as exc:
        if args.json:
            print(json.dumps({"type": "error", "status_code": exc.status_code, "message": exc.message}, ensure_ascii=False))
        else:
            print(f"Error [{exc.status_code}]: {exc.message}", file=sys.stderr)
        return 1
    except ValueError as exc:
        msg = f"invalid JSON in --input: {exc}" if isinstance(exc, json.JSONDecodeError) else str(exc)
        if args.json:
            print(json.dumps({"type": "error", "message": msg}, ensure_ascii=False))
        else:
            print(f"Error: {msg}", file=sys.stderr)
        return 1
