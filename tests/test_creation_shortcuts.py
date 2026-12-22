from unittest.mock import Mock
import pytest

from lightx2v.cli.main import build_parser
from lightx2v.cli.commands.create import build_body, route


@pytest.mark.parametrize("cmd,task", [
    ("image", "t2i"), ("image --image a.png", "i2i"),
    ("video", "t2av"), ("video --first-frame a.png", "i2av"),
    ("video --last-frame b.png", "i2av"),
    ("video --reference a.png --reference b.wav", "ref2av"),
])
def test_route(cmd, task):
    assert route(build_parser().parse_args(cmd.split()))[0] == task


def test_conflict():
    args = build_parser().parse_args("video --reference a.png --first-frame b.png".split())
    with pytest.raises(ValueError):
        route(args)


def test_live_defaults_and_explicit_model():
    cli = Mock()
    args = build_parser().parse_args("video --prompt moon --duration 6".split())
    for model in ["model-a", "model-b"]:
        row = dict(task="t2av", model_cls=model, stage="single_stage")
        cli.list_models.return_value = dict(default_model_cls={"t2av": model}, models=[row])
        cli.model_specs.return_value = dict(specs=[dict(row, parameters={
            "video_duration_seconds": {"default": 5}, "resolution_level": {"default": "768p"}})])
        assert build_body(cli,args) == dict(row, prompt="moon",video_duration_seconds=6,resolution_level="768p")
    args.model = "model-a"
    with pytest.raises(ValueError):
        build_body(cli,args)


def test_silent_pair(tmp_path):
    cli = Mock()
    pic = tmp_path / "a.png"
    pic.write_bytes(b"frame")
    args = build_parser().parse_args(["video","--model","Wan","--first-frame",str(pic),"--last-frame",str(pic)])
    row = dict(task="flf2v", model_cls="Wan", stage="single_stage")
    cli.list_models.return_value = dict(models=[row])
    cli.model_specs.return_value = dict(specs=[dict(row, parameters={}, inputs={
        "input_image":{"required":True},"input_last_frame":{"required":True}})])
    body = build_body(cli,args)
    assert body["task"] == "flf2v" and body["input_image"] == body["input_last_frame"]


def test_shortcut_quote_and_submit_share_selection(monkeypatch, capsys):
    from lightx2v.cli.commands import run
    from unittest.mock import MagicMock
    import json

    client = MagicMock()
    client.__enter__.return_value = client
    row = dict(task="t2av", model_cls="MiniMax-H3", stage="single_stage")
    client.list_models.return_value = dict(default_model_cls={"t2av": row["model_cls"]}, models=[row])
    client.model_specs.return_value = dict(specs=[dict(row, parameters={"video_duration_seconds": {"default": 5}})])
    client.quote.return_value = {"quoted_credits": 5}
    client.submit.return_value = {"task_id": "fixture"}
    client.query.return_value = {"status": "SUCCEED"}
    client.result_url.return_value = {"url": "https://example.invalid/video.mp4"}
    monkeypatch.setattr(run, "resolve_config", lambda: None)
    monkeypatch.setattr(run, "LightX2VClient", lambda *a, **kw: client)
    args = build_parser().parse_args("video --prompt sea --quote --no-download --json".split())
    assert args.handler(args) == 0
    client.list_models.assert_called_once()
    client.submit.assert_called_once_with(dict(row, prompt="sea", video_duration_seconds=5))
    assert client.quote.call_args == client.submit.call_args
    assert "MiniMax-H3" in capsys.readouterr().out


def test_silent_default_and_unavailable_explicit_model():
    cli = Mock()
    row = dict(task="t2v", model_cls="silent", stage="single_stage")
    cli.list_models.return_value = dict(models=[row], default_model_cls={"t2v": "silent"})
    cli.model_specs.return_value = dict(specs=[dict(row, parameters={})])
    args = build_parser().parse_args(["video", "--prompt", "moon"])
    assert build_body(cli, args) == dict(row, prompt="moon")
    args.model = "retired"
    with pytest.raises(ValueError, match="retired"):
        build_body(cli, args)
    cli.model_specs.assert_called_once()
