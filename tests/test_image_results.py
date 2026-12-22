from unittest.mock import Mock

from lightx2v.cli.commands._image_results import collect_image_results


def test_native_and_legacy_results(tmp_path):
    client = Mock()
    client.result_url.side_effect = lambda task, name: {"url": name}
    client.download.side_effect = lambda url: url.encode()
    result = {"task_id": "a", "name": "output_image", "url": "original"}
    task = {"outputs": {"output_image": "original"}}
    collect_image_results(client, task, result)
    assert "results" not in result
    task["outputs"].update({f"output_image_{i}": str(i) for i in range(2, 5)})
    collect_image_results(client, task, result)
    client.download.assert_not_called()
    assert len(result["results"]) == 4
    collect_image_results(client, task, result, tmp_path / "out.png")
    assert result["url"] == result["results"][0]["url"] == "original"
    for i in range(2, 5):
        assert (tmp_path / f"out-{i}.png").read_bytes() == f"output_image_{i}".encode()
