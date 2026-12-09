import argparse
import copy
import json
import shutil
import struct
import subprocess
import wave
import zlib
from pathlib import Path

import httpx
import pytest

from lightx2v.cli.client import LightX2VClient,ApiError
from lightx2v.cli.commands import models,run
from lightx2v.cli.main import main,build_parser
from lightx2v.cli.media import build_quote_body,probe_local_media


@pytest.fixture
def account(monkeypatch):
    monkeypatch.setenv('LIGHTX2V_BASE_URL','https://api.example.test')
    monkeypatch.setenv('LIGHTX2V_API_KEY','synthetic-test-key')


@pytest.mark.parametrize('argv', [['models','--json'],['query','task','--json'],['canvas','nodes','w','--json']])
def test_connection_errors_are_json_without_tracebacks(account,monkeypatch,capsys,argv):
    def offline(*args,**kwargs):raise httpx.ConnectError('synthetic confidential URL')
    monkeypatch.setattr(LightX2VClient,'_request',offline)
    assert main(argv)==1
    output=capsys.readouterr()
    error=json.loads(output.out)
    assert error['code']=='connection_unavailable'
    assert 'confidential' not in output.out and 'Traceback' not in output.err


def test_models_specs_uses_server_contract(account,monkeypatch,capsys):
    calls=[]
    def request(self,method,path,**kwargs):
        calls.append((method,path,kwargs));return {'specifications':[{'server_default':True}]}
    monkeypatch.setattr(LightX2VClient,'_request',request)
    assert main(['models','--task','i2v','--model-cls','example','--stage','single_stage','--json'])==0
    assert calls==[('GET','/api/v1/model/specs',{'params':{'task':'i2v','model_cls':'example','stage':'single_stage'}})]
    assert json.loads(capsys.readouterr().out)['specifications'][0]['server_default']


def test_models_filter_requires_task(account,monkeypatch,capsys):
    def unexpected(*args,**kwargs):pytest.fail('Invalid query must not contact server')
    monkeypatch.setattr(LightX2VClient,'_request',unexpected)
    assert main(['models','--model-cls','example','--json'])==2
    assert json.loads(capsys.readouterr().out)['code']=='invalid_arguments'


def test_models_http_errors_remain_structured(account,monkeypatch,capsys):
    def denied(*args,**kwargs):
        error=ApiError(403,'denied');error.payload={'code':'access_denied'};raise error
    monkeypatch.setattr(LightX2VClient,'_request',denied)
    assert main(['models','--json'])==1
    assert json.loads(capsys.readouterr().out)['error']['code']=='access_denied'


def test_quote_adapts_descriptors_without_changing_submission():
    body={'task':'s2v','input_image':{'type':'url','data':'https://example.test/image'},'input_audio':{'type':'media_ref','data':'task:example/output/voice.wav'},
          'input_meta':{'image':{'width':640,'height':480},'audio_seconds':2},'speed':1}
    original=copy.deepcopy(body)
    quote=build_quote_body(body,argparse.Namespace())
    assert body==original
    assert 'input_image' not in quote and 'input_audio' not in quote
    assert quote['input_meta']==original['input_meta']
    assert quote['speed']==1


@pytest.mark.parametrize('slot',['input_image','input_audio','input_video','input_last_frame'])
def test_remote_media_quote_requires_metadata_without_network(slot):
    with pytest.raises(ValueError,match='explicit input_meta'):
        build_quote_body({slot:{'type':'url','data':'https://example.test/media'}},argparse.Namespace())


def png(path,width=64,height=48):
    def chunk(kind,data):return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data))
    path.write_bytes(b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',width,height,8,2,0,0,0))+
                     chunk(b'IDAT',zlib.compress((b'\x00'+b'\x00'*(width*3))*height))+chunk(b'IEND',b''))


@pytest.mark.skipif(not shutil.which('ffprobe'),reason='local metadata test needs ffprobe')
def test_real_image_and_audio_metadata_are_used_for_quote(tmp_path):
    image=tmp_path/'image.png';png(image)
    audio=tmp_path/'voice.wav'
    with wave.open(str(audio),'wb') as f:
        f.setnchannels(1);f.setsampwidth(2);f.setframerate(8000);f.writeframes(b'\0\0'*8000)
    quote=build_quote_body({'task':'s2v','input_image':{},'input_audio':{}},argparse.Namespace(image=str(image),audio=str(audio)))
    assert quote['input_meta']['image']=={'width':64,'height':48}
    assert quote['input_meta']['audio_seconds']==pytest.approx(1)


@pytest.mark.skipif(not (shutil.which('ffmpeg') and shutil.which('ffprobe')),reason='video metadata test needs FFmpeg')
def test_real_video_metadata(tmp_path):
    video=tmp_path/'video.mp4'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=size=64x48:rate=5:duration=1','-an','-c:v','mpeg4',str(video)],check=True,capture_output=True)
    descriptor=probe_local_media(str(video),'video')
    assert descriptor['width']==64 and descriptor['height']==48
    assert descriptor['duration_seconds']==pytest.approx(1)


def test_missing_probe_has_actionable_error_and_does_not_submit(account,tmp_path,monkeypatch,capsys):
    image=tmp_path/'image.png';png(image)
    def missing(*args,**kwargs):raise FileNotFoundError('ffprobe')
    monkeypatch.setattr(subprocess,'run',missing)
    def forbidden(*args,**kwargs):pytest.fail('Unquoted request must not be submitted')
    monkeypatch.setattr(LightX2VClient,'submit',forbidden)
    assert main(['run','i2v/example','--prompt','probe','--image',str(image),'--quote','--json'])==1
    assert 'ffprobe' in json.loads(capsys.readouterr().out)['message']


def test_quote_then_submit_keeps_actual_media_and_omits_quote_only_metadata(account,tmp_path,monkeypatch,capsys):
    image=tmp_path/'image.png';png(image);calls=[]
    def request(self,method,path,**kwargs):
        calls.append((path,copy.deepcopy(kwargs)))
        if path.endswith('/quote'):return {'quoted_credits':1}
        if path.endswith('/submit'):return {'task_id':'synthetic','quoted_credits':1}
        if path.endswith('/query'):return {'status':'SUCCEED'}
        if path.endswith('/result_url'):return {'url':'https://example.test/output.mp4'}
        pytest.fail(path)
    monkeypatch.setattr(LightX2VClient,'_request',request)
    metadata='{"input_meta":{"image":{"width":64,"height":48}}}'
    assert main(['run','i2v/example','--prompt','probe','--image',str(image),'--input',metadata,'--quote','--no-download','--json'])==0
    quote=calls[0][1]['json'];submit=calls[1][1]['json']
    assert 'input_image' not in quote and quote['input_meta']['image']['width']==64
    assert submit['input_image']['type']=='base64' and 'input_meta' not in submit


def test_quote_allows_omitted_media_and_preserves_explicit_metadata_without_probe(monkeypatch):
    def forbidden(*args,**kwargs):pytest.fail('Explicit metadata must not spawn ffprobe')
    monkeypatch.setattr(subprocess,'run',forbidden)
    assert build_quote_body({'task':'t2v','input_image':None},argparse.Namespace())=={'task':'t2v'}
    body={'input_image':{},'input_meta':{'image':{'width':64,'height':48}}}
    assert build_quote_body(body,argparse.Namespace(image='local.png'))['input_meta']==body['input_meta']


def test_run_reports_quote_without_inventing_channel_multiplier(account, monkeypatch, capsys):
    monkeypatch.setattr(LightX2VClient, 'submit', lambda *a, **k: {'task_id': 'qa-task', 'quoted_credits': 400})
    monkeypatch.setattr(LightX2VClient, 'query', lambda *a, **k: {'task_id': 'qa-task', 'status': 'SUCCEED'})
    monkeypatch.setattr(LightX2VClient, 'result_url', lambda *a, **k: {'url': 'https://example.test/qa.mp4'})
    assert main(['run', 't2av/MiniMax-H3-API', '--prompt', 'QA fixture', '--no-download', '--json']) == 0
    output = capsys.readouterr().out
    assert '400' in output
    assert '2x' not in output and '2倍' not in output


@pytest.mark.parametrize("task,slot", [("vsr", "input_video"), ("isr", "input_image")])
def test_restoration_run_does_not_require_a_placeholder_prompt(account,monkeypatch,capsys,task,slot):
    submitted=[]
    monkeypatch.setattr(LightX2VClient,"submit",lambda self,body:(submitted.append(copy.deepcopy(body)) or {"task_id":"qa-restoration"}))
    monkeypatch.setattr(LightX2VClient,"query",lambda *a,**kw:{"status":"SUCCEED"})
    monkeypatch.setattr(LightX2VClient,"result_url",lambda *a,**kw:{"url":"https://example.test/output"})
    body={slot:{"type":"media_ref","data":"task:qa/output/original"},"vsr_preset":"1080_standard"}
    assert main(["run",task+"/SwiftVR","--input",json.dumps(body),"--no-download","--json"])==0
    assert "prompt" not in submitted[0]
    assert submitted[0][slot]==body[slot]


def test_missing_required_prompt_remains_a_server_validation_failure(account,monkeypatch,capsys):
    def reject(*args,**kwargs):
        raise ApiError(422,"prompt_required")
    monkeypatch.setattr(LightX2VClient,"submit",reject)
    monkeypatch.setattr(LightX2VClient,"query",lambda *a,**kw:pytest.fail("Rejected task must not be polled"))
    assert main(["run","t2i/Qwen-Image-2512","--no-download","--json"])==1
    assert "prompt_required" in capsys.readouterr().out


def test_seed_audio_run_submits_once_and_downloads_output_audio(account, tmp_path, monkeypatch, capsys):
    queries = []

    def request(self, method, path, **kwargs):
        queries.append((path, kwargs))
        if path.endswith("/submit"):
            assert kwargs["headers"] == {"Idempotency-Key": "seed-test"}
            assert kwargs["json"]["task"] == "t2a"
            assert kwargs["json"]["reference_speakers"] == ["zh_female_vv_uranus_bigtts"]
            return {"task_id": "seed-task", "quoted_credits": 1800}
        if path.endswith("/query"):
            return {"status": "SUCCEED"}
        if path.endswith("/result_url"):
            assert kwargs["params"]["name"] == "output_audio"
            return {"url": "https://example.test/result.wav"}
        pytest.fail(path)

    monkeypatch.setattr(LightX2VClient, "_request", request)
    monkeypatch.setattr(LightX2VClient, "download", lambda *_: b"RIFF0000WAVE")
    monkeypatch.chdir(tmp_path)
    assert main(["run", "t2a/seed-audio-1.5", "--prompt", "Use @Audio1 to say hello.",
                 "--input", '{"reference_speakers":["zh_female_vv_uranus_bigtts"]}',
                 "--idempotency-key", "seed-test", "--json"]) == 0
    assert (tmp_path / "output.wav").read_bytes() == b"RIFF0000WAVE"
    assert sum(path.endswith("/submit") for path, _ in queries) == 1
    assert "output_audio" in capsys.readouterr().out


def test_dubbing_languages_submit_in_parallel_and_keep_partial_results(account, tmp_path, monkeypatch, capsys):
    import threading

    submitted = []
    submissions_started = threading.Barrier(3, timeout=5)
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"fixture")
    output = tmp_path / "dubbed"

    def request(self, method, path, **kwargs):
        if path.endswith("/specs"):
            return {"specs": [{"parameters": {"target_language": {"options": ["ja", "ko", "es"]}}}]}
        if path.endswith("/submit"):
            body = kwargs["json"]
            submitted.append(body)
            submissions_started.wait()
            if body["target_language"] == "es":
                raise ApiError(409, "Active task limit reached")
            return {"task_id": f"task-{body['target_language']}", "quoted_credits": 20}
        if path.endswith("/query"):
            assert len(submitted) == 3
            return {"status": "SUCCEED"}
        if path.endswith("/result_url"):
            return {"url": f"https://api.example.test/{kwargs['params']['task_id']}.mp4"}
        pytest.fail(path)

    monkeypatch.setattr(LightX2VClient, "_request", request)
    monkeypatch.setattr(LightX2VClient, "download", lambda self, url: url.encode())
    status = main(["run", "dub/LightDubber", "--video", str(video), "--target-language", "ja, KO,ja,es",
                   "--source-language", "zh", "--output-dir", str(output), "--json"])

    assert status == 1
    assert {body["target_language"] for body in submitted} == {"ja", "ko", "es"}
    assert all(body["source_language"] == "zh" and body["input_video"] == submitted[0]["input_video"]
               for body in submitted)
    done = json.loads(capsys.readouterr().out.splitlines()[-1])
    ja, ko, es = done["result"]["items"]
    assert done["success"] is False
    assert ja["task_id"] == "task-ja" and ko["task_id"] == "task-ko"
    assert es == {"target_language": "es", "status": "NOT_ACCEPTED",
                  "error": {"status_code": 409, "message": "Active task limit reached"}}
    assert {path.name for path in output.iterdir()} == {"clip-ja.mp4", "clip-ko.mp4"}


def test_invalid_dubbing_language_rejects_entire_list_before_submitting(account, monkeypatch, capsys):
    def request(self, method, path, **kwargs):
        assert path == "/api/v1/model/specs"
        return {"specs": [{"parameters": {"target_language": {"options": ["ja"]}}}]}

    monkeypatch.setattr(LightX2VClient, "_request", request)
    assert main(["run", "dub/LightDubber", "--target-language", "ja,xx", "--json"]) == 1
    assert "Unsupported target languages: xx" in json.loads(capsys.readouterr().out)["message"]
