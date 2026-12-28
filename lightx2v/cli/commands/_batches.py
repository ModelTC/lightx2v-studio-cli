"""Ordered, independently downloadable generation results."""

import time
from uuid import uuid4
from pathlib import Path
from lightx2v.cli.output import default_output_path


# Midjourney can deliver individual images even if the batch fails.
RESULT_STATES = {"SUCCEED": "succeeded", "FAILED": "failed", "REJECT": "failed", "CANCEL": "cancelled"}


def collect(client, console, batch, output=None, position=None):
    by_item = {i["item_id"]: i for i in batch["items"]}
    results = []
    success = True
    for slot in sorted(batch["results"], key=lambda r: r["position"]):
        pos = slot["position"]
        if position is not None and position != pos:
            continue
        item = by_item[slot["item_id"]]
        name = slot["output_name"]
        task_id = slot.get("task_id") or item["task_id"]
        state = RESULT_STATES.get(slot.get("status"), item["state"])
        row = dict(position=pos, state=state, task_id=task_id, name=name)
        results.append(row)
        if state != "succeeded":
            success = False
            console.println(f"{pos}: {state}")
            continue
        url = client.result_url(task_id, name).get("url")
        if not url:
            success = False
            continue
        row["url"] = url
        if output:
            path = Path(output)
            if position is None and pos > 1:
                path = path.with_name(f"{path.stem}-{pos}{path.suffix}")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(client.download(url))
            row["saved"] = str(path.resolve())
        console.println(row.get("saved") or url)
    success = success and bool(results)
    console.finish(
        success=success,
        result=dict(
            batch_id=batch["batch_id"],
            results=results,
            **(results[0] if results else {}),
        ),
    )
    return 0 if success else 1


def run(client, console, args, body):
    req = dict(params=body, count=args.count)
    quote = client.batch_quote(req)
    console.event("quote", quoted_credits=quote["total"])
    console.println(f"quoted_credits: {quote['total']}")
    key = args.request_id or str(uuid4())
    console.event("request", request_id=key)
    console.println(f"request_id: {key}")
    data = client.batch_submit(
        dict(req, request_id=key, quote_version=quote["version"])
    )
    bid = data["batch_id"]
    console.event("submit", batch_id=bid)
    console.println(f"batch_id: {bid}")
    deadline = time.monotonic() + args.timeout
    while any(
        r["state"] in ("active", "waiting", "reconciling") for r in data["items"]
    ):
        if time.monotonic() >= deadline:
            console.finish(success=False, result={"batch_id": bid, "status": "timeout"})
            console.println(f"Timed out. Check lightx2v result {bid} --batch")
            return 1
        time.sleep(max(args.poll_interval, 0.5))
        data = client.batch_get(bid)
    output = (
        None
        if args.no_download
        else args.output or default_output_path(body["task"], body)
    )
    return collect(client, console, data, output)
