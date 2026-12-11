from types import SimpleNamespace

import pytest

from lightx2v.cli.client import ApiError
from lightx2v.cli.commands import run


def test_explicit_caption_wait_retries_only_caption_output(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(run.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(run.time, "sleep", lambda seconds: now.__setitem__(0, now[0] + seconds))
    calls = []

    def result_url(task_id, name, *, timeout):
        calls.append((task_id, name, timeout))
        if len(calls) == 1:
            err = ApiError(409, "pending")
            err.payload = {"code": "caption_pending"}
            raise err
        return {"url": "caption.mp4"}

    assert run._wait_for_caption(SimpleNamespace(result_url=result_url), "id", 2, 0.5) == {"url": "caption.mp4"}
    assert calls == [("id", run.CAPTION_OUTPUT, 2), ("id", run.CAPTION_OUTPUT, 1.5)]


def test_caption_timeout_reports_original_task_and_only_uses_remaining_time(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(run.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(run.time, "sleep", lambda seconds: now.__setitem__(0, now[0] + seconds))

    def result_url(task_id, name, *, timeout):
        raise ApiError(404, "Postprocess caption_render not found for task id")

    with pytest.raises(ApiError, match=r"lightx2v result id --name subtitle_output_video") as raised:
        run._wait_for_caption(SimpleNamespace(result_url=result_url), "id", 0.15, 1)
    assert raised.value.status_code == 408
    assert now == [0.15]


@pytest.mark.parametrize("status", [401, 404, 409])
def test_caption_terminal_errors_are_preserved(status):
    def result_url(task_id, name, *, timeout):
        raise ApiError(status, "terminal error")

    with pytest.raises(ApiError, match="terminal error") as raised:
        run._wait_for_caption(SimpleNamespace(result_url=result_url), "id", run.time.monotonic() + 1, 0.05)
    assert raised.value.status_code == status
