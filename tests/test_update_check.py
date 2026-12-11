import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from lightx2v import __version__
from lightx2v.cli.client import LightX2VClient
from lightx2v.cli.config import CliConfig
from lightx2v.cli.main import build_parser
from lightx2v.cli.update_check import UpdateChecker, compare_versions


def test_compare_versions_handles_semver_core_and_prerelease():
    assert compare_versions("0.2.0", "0.1.9") > 0
    assert compare_versions("1.0.0", "1.0.0") == 0
    assert compare_versions("1.0.0-rc.1", "1.0.0") < 0


def test_update_checker_emits_once_per_day_and_marks_minimum_version(tmp_path):
    cache = tmp_path / "update-check.json"
    now = datetime(2026, 8, 14, tzinfo=timezone.utc)
    checker = UpdateChecker(current_version="0.1.0", cache_path=cache, now=lambda: now)
    checker.observe_headers(
        {
            "X-LightX2V-CLI-Latest-Version": "0.2.0",
            "X-LightX2V-CLI-Min-Version": "0.1.5",
            "X-LightX2V-CLI-Update-URL": "https://example.test/install.sh",
        }
    )

    notice = checker.consume_notice()
    assert "may be incompatible" in notice
    assert "lightx2v update" in notice
    assert checker.consume_notice() is None

    next_process = UpdateChecker(current_version="0.1.0", cache_path=cache, now=lambda: now + timedelta(hours=1))
    next_process.observe_headers({"X-LightX2V-CLI-Latest-Version": "0.2.0"})
    assert next_process.consume_notice() is None

    next_day = UpdateChecker(current_version="0.1.0", cache_path=cache, now=lambda: now + timedelta(days=1, seconds=1))
    next_day.observe_headers({"X-LightX2V-CLI-Latest-Version": "0.2.0"})
    assert "New LightX2V CLI version available" in next_day.consume_notice()

    state = json.loads(cache.read_text(encoding="utf-8"))
    assert state["latest_version"] == "0.2.0"


def test_client_sends_version_and_prints_server_update_notice_once(tmp_path, capsys):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["user-agent"] == f"lightx2v-cli/{__version__}"
        return httpx.Response(
            200,
            headers={"X-LightX2V-CLI-Latest-Version": "99.0.0"},
            json={"models": []},
        )

    client = LightX2VClient(CliConfig(base_url="https://example.test", api_key="apikey_test"))
    client._client.close()
    client._client = httpx.Client(
        base_url="https://example.test",
        transport=httpx.MockTransport(handler),
        headers={"User-Agent": f"lightx2v-cli/{__version__}"},
    )
    client._update_checker.cache_path = tmp_path / "update-check.json"

    with client:
        client.list_models()

    assert "New LightX2V CLI version available: 99.0.0" in capsys.readouterr().err


def test_disabled_update_checker_stays_silent(tmp_path):
    checker = UpdateChecker(
        current_version="0.2.0",
        cache_path=tmp_path / "update-check.json",
        enabled=False,
    )
    checker.observe_headers({"X-LightX2V-CLI-Latest-Version": "0.3.0"})

    assert checker.consume_notice() is None
    assert not checker.cache_path.exists()


def test_root_parser_exposes_version_and_update_command(capsys):
    parser = build_parser()
    assert parser.parse_args(["update"]).command == "update"

    try:
        parser.parse_args(["--version"])
    except SystemExit as exc:
        assert exc.code == 0
    else:
        raise AssertionError("--version should terminate parsing")
    assert f"lightx2v {__version__}" in capsys.readouterr().out


def test_structured_notice_preserves_version_fields_and_throttling(tmp_path):
    checker = UpdateChecker(current_version='0.3.4', cache_path=tmp_path / 'updates.json')
    checker.observe_headers({'X-LightX2V-CLI-Latest-Version': '0.4.0',
                             'X-LightX2V-CLI-Min-Version': '0.3.5'})
    assert checker.consume_update() == {
        'type': 'update_available', 'current_version': '0.3.4',
        'latest_version': '0.4.0', 'minimum_version': '0.3.5',
        'requires_update': True, 'update_command': 'lightx2v update',
    }
    assert checker.consume_update() is None


@pytest.mark.parametrize('argv', [
    ['models', '--json'], ['canvas', 'nodes', 'synthetic-canvas', '--json'], ['doctor', '--json'],
    ['query', 'synthetic-task', '--json'],
])
def test_json_commands_report_updates_on_stderr_without_changing_stdout(tmp_path, monkeypatch, capsys, argv):
    from lightx2v.cli.main import main
    monkeypatch.setenv('LIGHTX2V_BASE_URL', 'https://example.test')
    monkeypatch.setenv('LIGHTX2V_API_KEY', 'synthetic-key')
    real_http = httpx.Client
    real_init = LightX2VClient.__init__
    calls = []
    def handler(request):
        calls.append(request)
        data = {'models': []} if request.url.path.endswith('/model/list') else (
            {'protocol': 'public-canvas-v1', 'account_allowed': True} if request.url.path.endswith('/doctor')
            else {'task_id': 'synthetic-task', 'status': 'SUCCEED'})
        return httpx.Response(200, headers={'X-LightX2V-CLI-Latest-Version': '99.0.0'}, json=data)
    def init(self, *args, **kwargs):
        real_init(self, *args, **kwargs)
        self._update_checker.cache_path = tmp_path / 'updates.json'
    monkeypatch.setattr(LightX2VClient, '__init__', init)
    monkeypatch.setattr(httpx, 'Client', lambda *a, **kw: real_http(*a, **kw, transport=httpx.MockTransport(handler)))
    assert main(argv) == 0
    first = capsys.readouterr()
    result = json.loads(first.out)
    assert 'update_available' not in first.out
    update = json.loads(first.err)
    assert update['type'] == 'update_available'
    assert update['latest_version'] == '99.0.0'
    assert update['requires_update'] is False
    assert main(argv) == 0
    second = capsys.readouterr()
    assert json.loads(second.out) == result
    assert second.err == ''
    assert len(calls) == (4 if argv[0] == 'canvas' else 2)  # Only existing business requests.


def test_invalid_and_older_versions_do_not_create_notifications(tmp_path):
    for version in ['bad-version', '0.1.0', '0.3.4']:
        checker = UpdateChecker(current_version='0.3.4', cache_path=tmp_path / 'updates.json')
        checker.observe_headers({'X-LightX2V-CLI-Latest-Version': version})
        assert checker.consume_update() is None
    assert not (tmp_path / 'updates.json').exists()


@pytest.mark.parametrize('quiet', [False, True])
def test_json_update_on_http_failure_preserves_failure_and_quiet(tmp_path, monkeypatch, capsys, quiet):
    from argparse import Namespace
    from lightx2v.cli.commands._task_ops import with_client
    monkeypatch.setenv('LIGHTX2V_BASE_URL', 'https://example.test')
    monkeypatch.setenv('LIGHTX2V_API_KEY', 'synthetic-key')
    real_http, real_init = httpx.Client, LightX2VClient.__init__
    def init(self, *args, **kwargs):
        real_init(self, *args, **kwargs)
        self._update_checker.cache_path = tmp_path / 'updates.json'
    monkeypatch.setattr(LightX2VClient, '__init__', init)
    monkeypatch.setattr(httpx, 'Client', lambda *a, **kw: real_http(*a, **kw, transport=httpx.MockTransport(
        lambda request: httpx.Response(503, headers={'X-LightX2V-CLI-Latest-Version': '99.0.0'}, json={'error': 'unavailable'}))))
    assert with_client(Namespace(json=True, quiet=quiet), lambda client, args, console: client.list_models()) == 1
    captured = capsys.readouterr()
    assert json.loads(captured.out)['status_code'] == 503
    if quiet:
        assert captured.err == ''
        assert not (tmp_path / 'updates.json').exists()
    else:
        assert json.loads(captured.err)['type'] == 'update_available'
