from unittest.mock import Mock
from lightx2v.cli.commands._batches import collect, run
from lightx2v.cli.main import build_parser


def test_order_and_selection(tmp_path):
    args = build_parser().parse_args(
        [
            "run",
            "t2i/midjourney-imagine",
            "--count",
            "4",
            "--request-id",
            "key",
            "--no-download",
        ]
    )
    client, console = Mock(), Mock()
    data = {
        "batch_id": "batch",
        "items": [dict(item_id="i", task_id="t", state="succeeded")],
        "results": [
            dict(
                item_id="i",
                position=n,
                output_name="output_image" if n == 1 else f"output_image_{n}",
            )
            for n in (4, 2, 3, 1)
        ],
    }
    client.batch_quote.return_value = dict(version="v", total=360)
    client.batch_submit.return_value = data
    client.result_url.side_effect = lambda tid, name: dict(url=name)
    client.download.side_effect = lambda url: url.encode()
    assert run(client, console, args, dict(task="t2i")) == 0
    client.batch_submit.assert_called_once_with(
        dict(count=4, request_id="key", quote_version="v", params=dict(task="t2i"))
    )
    client.download.assert_not_called()
    assert console.finish.call_args.kwargs["result"]["url"] == "output_image"
    assert collect(client, console, data, tmp_path / "only.png", 2) == 0
    assert (tmp_path / "only.png").read_bytes() == b"output_image_2"
    assert collect(client, console, data, tmp_path / "image.png") == 0
    assert (tmp_path / "image-4.png").read_bytes() == b"output_image_4"


def test_batch_uses_each_midjourney_result_task(tmp_path):
    client, console = Mock(), Mock()
    batch = {
        "batch_id": "batch",
        "items": [dict(item_id="i", task_id="t1", state="succeeded")],
        "results": [
            dict(item_id="i", position=n, task_id=f"t{n}", status="SUCCEED", output_name="output_image")
            for n in (4, 2, 3, 1)
        ],
    }
    client.result_url.side_effect = lambda tid, name: dict(url=tid)
    client.download.side_effect = lambda url: url.encode()
    assert collect(client, console, batch, tmp_path / "image.png") == 0
    rows = console.finish.call_args.kwargs["result"]["results"]
    assert [r["task_id"] for r in rows] == ["t1", "t2", "t3", "t4"]
    assert (tmp_path / "image-4.png").read_bytes() == b"t4"
    assert collect(client, console, batch, tmp_path / "only.png", 2) == 0
    assert (tmp_path / "only.png").read_bytes() == b"t2"

    batch["items"][0]["state"] = "failed"
    batch["results"][0]["status"] = "FAILED"
    client.result_url.reset_mock()
    assert collect(client, console, batch) == 1
    assert [c.args[0] for c in client.result_url.call_args_list] == ["t1", "t2", "t3"]
    assert collect(client, console, batch, position=2) == 0
