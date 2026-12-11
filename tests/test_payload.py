from argparse import Namespace

import pytest

from lightx2v.cli.payload import apply_convenience_flags


def test_resolution_level_is_forwarded_to_submit_body():
    body = {"task": "t2av", "model_cls": "MiniMax-H3"}
    args = Namespace(
        shape=None,
        resolution_level="768p",
        aspect_ratio="9:16",
        duration=None,
        vsr_preset=None,
        vsr_input_slot=None,
    )

    apply_convenience_flags(body, args)

    assert body["resolution_level"] == "768p"
    assert body["aspect_ratio"] == "9:16"


def test_duration_uses_model_aware_server_field():
    body = {"task": "t2av", "model_cls": "MiniMax-H3"}
    args = Namespace(
        shape=None,
        resolution_level="768p",
        aspect_ratio="9:16",
        duration=15,
        vsr_preset=None,
        vsr_input_slot=None,
    )

    apply_convenience_flags(body, args)

    assert type(body["video_duration_seconds"]) is int
    assert body["video_duration_seconds"] == 15
    assert "target_video_length" not in body


@pytest.mark.parametrize("task", ["t2av", "i2av", "ref2av"])
@pytest.mark.parametrize("duration", [4.0, 15.0])
def test_video_duration_serializes_as_contract_integer(task, duration):
    body = {"task": task}
    apply_convenience_flags(body, Namespace(duration=duration))
    assert type(body["video_duration_seconds"]) is int
    assert body["video_duration_seconds"] == duration


@pytest.mark.parametrize("duration", [4.5, float("nan"), float("inf")])
def test_video_duration_rejects_non_integer_without_rounding(duration):
    with pytest.raises(ValueError, match="whole number"):
        apply_convenience_flags({"task": "i2av"}, Namespace(duration=duration))


def test_audio_quote_duration_preserves_fractional_seconds():
    body = {"task": "s2v"}
    apply_convenience_flags(body, Namespace(duration=4.464))
    assert body["input_meta"]["audio_seconds"] == 4.464
