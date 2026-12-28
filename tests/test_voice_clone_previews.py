import json

import httpx
import pytest

from lightx2v.cli.client import LightX2VClient
from lightx2v.cli.config import CliConfig
from lightx2v.cli.main import main


@pytest.fixture
def clone_service(monkeypatch, tmp_path):
    monkeypatch.setenv('LIGHTX2V_BASE_URL', 'https://api.example.test')
    monkeypatch.setenv('LIGHTX2V_API_KEY', 'synthetic-test-key')
    reference = tmp_path / 'reference.wav'
    reference.write_bytes(b'synthetic-reference')
    calls, previews, failures = [], {}, {}
    original_client = httpx.Client

    def serve(request):
        path = request.url.path
        calls.append((request.method, path, dict(request.url.params)))
        if path == '/api/v1/voice/clone':
            return httpx.Response(200, json={'speaker_id': 'voice-1', 'provider': 'fish_s2'})
        if path == '/api/v1/voice/clone/voice-1/preview':
            language = request.url.params['language']
            assert request.url.params['fixed'] == 'true'
            failure = failures.get(language)
            if failure == 'transport':
                raise httpx.ReadTimeout('sensitive upstream address', request=request)
            if failure:
                return httpx.Response(failure, json={'error': 'Voice provider is busy'})
            previews[language] = f'https://media.example.test/{language}.wav'
            return httpx.Response(200, json={'preview_urls': dict(previews)})
        if path == '/api/v1/voice/clone/save':
            assert json.loads(request.content) == {'speaker_id': 'voice-1', 'name': '角色A'}
            if failures.get('save'):
                return httpx.Response(503, json={'error': 'Save unavailable'})
            return httpx.Response(200, json={'speaker_id': 'voice-1', 'preview_urls': dict(previews)})
        pytest.fail(f'Unexpected request: {request.method} {path}')

    def make_client(*args, **kwargs):
        return original_client(*args, **kwargs, transport=httpx.MockTransport(serve))

    monkeypatch.setattr(httpx, 'Client', make_client)
    return reference, calls, failures


def test_preview_client_uses_fixed_language_without_tts_or_download(clone_service):
    _, calls, _ = clone_service
    with LightX2VClient(CliConfig('https://api.example.test', 'synthetic-test-key'),
                       notify_updates=False) as client:
        result = client.generate_voice_clone_preview('voice-1', 'zh')
    assert list(result['preview_urls']) == ['zh']
    assert calls == [('POST', '/api/v1/voice/clone/voice-1/preview',
                      {'language': 'zh', 'fixed': 'true'})]


@pytest.mark.parametrize('save', [False, True])
def test_create_generates_both_previews_before_optional_save(clone_service, capsys, save):
    reference, calls, _ = clone_service
    args = ['voice-clone', 'create', str(reference), '--json']
    if save:
        args += ['--save-name', '角色A']
    assert main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['speaker_id'] == 'voice-1'
    assert set(result['preview_urls']) == {'zh', 'en'}
    assert not result.get('preview_errors')
    assert [path for _, path, _ in calls] == [
        '/api/v1/voice/clone',
        '/api/v1/voice/clone/voice-1/preview',
        '/api/v1/voice/clone/voice-1/preview',
    ] + (['/api/v1/voice/clone/save'] if save else [])
    assert [query['language'] for _, _, query in calls if query] == ['zh', 'en']
    if save:
        assert set(result['saved_voice_clone']['preview_urls']) == {'zh', 'en'}


@pytest.mark.parametrize('failed_languages', [('zh',), ('en',), ('zh', 'en')])
def test_preview_busy_preserves_clone_and_saves_available_previews(
    clone_service, capsys, failed_languages,
):
    reference, calls, failures = clone_service
    failures.update({language: 429 for language in failed_languages})
    assert main(['voice-clone', 'create', str(reference), '--save-name', '角色A', '--json']) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['speaker_id'] == 'voice-1'
    assert set(result['preview_errors']) == set(failed_languages)
    assert all(error['status_code'] == 429 for error in result['preview_errors'].values())
    assert set(result['saved_voice_clone']['preview_urls']) == {'zh', 'en'} - set(failed_languages)
    assert sum(path == '/api/v1/voice/clone' for _, path, _ in calls) == 1
    assert len(calls) == 4  # Each language is attempted once; save still runs.


def test_preview_connection_failure_preserves_result_without_exposing_transport_details(
    clone_service, capsys,
):
    reference, _, failures = clone_service
    failures['zh'] = 'transport'
    assert main(['voice-clone', 'create', str(reference), '--save-name', '角色A', '--json']) == 0
    output = capsys.readouterr()
    result = json.loads(output.out)
    assert result['speaker_id'] == 'voice-1'
    assert result['preview_errors']['zh']['code'] == 'connection_unavailable'
    assert set(result['saved_voice_clone']['preview_urls']) == {'en'}
    assert 'sensitive' not in output.out + output.err


def test_save_failure_retains_created_id_and_previews(clone_service, capsys):
    reference, _, failures = clone_service
    failures['save'] = True
    assert main(['voice-clone', 'create', str(reference), '--save-name', '角色A', '--json']) == 1
    result = json.loads(capsys.readouterr().out)
    assert result['speaker_id'] == 'voice-1'
    assert set(result['preview_urls']) == {'zh', 'en'}
    assert result['save_error']['status_code'] == 503


def test_standalone_save_does_not_generate_again(clone_service, capsys):
    _, calls, _ = clone_service
    assert main(['voice-clone', 'save', 'voice-1', '角色A', '--json']) == 0
    assert json.loads(capsys.readouterr().out)['speaker_id'] == 'voice-1'
    assert calls == [('POST', '/api/v1/voice/clone/save', {})]
