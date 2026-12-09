import json

import pytest

from lightx2v.cli.client import LightX2VClient
from lightx2v.cli.main import main


@pytest.mark.parametrize('task_type,outputs,explicit,expected', [
    ('tts', {'output_audio': 'audio-ref'}, None, 'output_audio'),
    ('voice-clone', {'output_audio': 'audio-ref'}, None, 'output_audio'),
    ('future-audio-model', {'output_audio': 'audio-ref'}, None, 'output_audio'),
    ('t2i', {'output_image': 'image-ref'}, None, 'output_image'),
    ('t2v', {'output_video': 'video-ref'}, None, 'output_video'),
    ('t2v', {'output_video': 'video-ref', 'output_audio': 'audio-ref'}, None, 'output_video'),
    ('t2v', {'output_video': 'video-ref', 'output_audio': 'audio-ref'}, 'output_audio', 'output_audio'),
])
def test_result_uses_available_original_outputs(monkeypatch, tmp_path, capsys, task_type, outputs, explicit, expected):
    monkeypatch.setenv('LIGHTX2V_BASE_URL', 'https://api.example.test')
    monkeypatch.setenv('LIGHTX2V_API_KEY', 'synthetic-test-key')
    monkeypatch.setattr(LightX2VClient, 'query', lambda *args: {'status': 'SUCCEED', 'task_type': task_type, 'outputs': outputs})
    requested = []
    def result_url(_self, task_id, name):
        requested.append((task_id, name))
        assert name in outputs, 'must not request a video output from an audio-only task'
        return {'url': 'https://example.test/original'}
    monkeypatch.setattr(LightX2VClient, 'result_url', result_url)
    monkeypatch.setattr(LightX2VClient, 'download', lambda *args: b'original-output-bytes')
    target = tmp_path / 'selected-original'
    argv = ['result', 'qa-result-task', '-o', str(target), '--json']
    if explicit:
        argv += ['--name', explicit]
    assert main(argv) == 0
    assert requested == [('qa-result-task', expected)]
    assert target.read_bytes() == b'original-output-bytes'
    assert json.loads(capsys.readouterr().out)['name'] == expected
