from pathlib import Path


def collect_image_results(client, task, payload, output=None):
    """Keep the primary result contract and expose all four native MJ images."""
    names = ("output_image", "output_image_2", "output_image_3", "output_image_4")
    outputs = task.get("outputs") or {}
    if payload["name"] != names[0] or not all(key in outputs for key in names):
        return
    results = [{"name": names[0], "url": payload["url"]}]
    if "saved" in payload:
        results[0]["saved"] = payload["saved"]
    for index, name in enumerate(names[1:], 2):
        url = client.result_url(payload["task_id"], name).get("url")
        if not url:
            raise ValueError(f"Missing result URL for {name}")
        item = {"name": name, "url": url}
        if output:
            path = Path(output)
            path = path.with_name(f"{path.stem}-{index}{path.suffix}")
            path.write_bytes(client.download(url))
            item["saved"] = str(path.resolve())
        results.append(item)
    payload["results"] = results
