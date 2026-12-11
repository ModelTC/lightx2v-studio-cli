from __future__ import annotations

import base64
import mimetypes
import json
import math
import subprocess
from copy import deepcopy
from pathlib import Path


def probe_local_media(path: str, kind: str) -> dict:
    """Read local headers with the same ffprobe tool used by the server."""
    file_path=Path(path).expanduser().resolve()
    if not file_path.is_file():raise ValueError('Local media file does not exist')
    try:
        completed=subprocess.run(['ffprobe','-v','error','-show_streams','-show_format',
                                  '-of','json',str(file_path)],capture_output=True,timeout=30,check=True)
        data=json.loads(completed.stdout)
    except FileNotFoundError:
        raise ValueError('Local media quoting needs ffprobe (FFmpeg), or explicit input_meta in --input') from None
    except (subprocess.SubprocessError,ValueError):
        raise ValueError('Cannot read local media metadata; check the file or supply input_meta in --input') from None
    stream=next((s for s in data.get('streams',[]) if s.get('codec_type')==('video' if kind=='image' else kind)),None)
    if stream is None:raise ValueError(f'Local file has no {kind} stream')
    result={}
    if kind in ('image','video'):
        width,height=stream.get('width'),stream.get('height')
        if not isinstance(width,int) or not isinstance(height,int) or min(width,height)<=0:
            raise ValueError('Cannot determine local image/video dimensions')
        result.update(width=width,height=height)
    if kind in ('video','audio'):
        # Submission billing probes the container duration, including an audio tail.
        try:duration=float(data.get('format',{}).get('duration') or stream.get('duration') or 0)
        except (TypeError,ValueError):duration=0
        if not math.isfinite(duration) or duration<=0:raise ValueError('Cannot determine local audio/video duration')
        result['duration_seconds']=duration
    return result


def build_quote_body(body: dict, args) -> dict:
    """Adapt media descriptors only; the server owns model and pricing rules."""
    media_fields={'input_image','input_video','input_audio','input_last_frame'}
    quote={key:value for key,value in body.items() if key not in media_fields and key!='input_meta'}
    metadata=deepcopy(body.get('input_meta',{}))
    if not isinstance(metadata,dict):raise ValueError('input_meta must be an object')
    for flag,slot,singular,plural in (
        ('image','input_image','image','images'),('video','input_video','video','videos'),
        ('audio','input_audio','audio_seconds','audio_seconds'),
        (None,'input_last_frame','last_frame','last_frames'),
    ):
        if slot not in body or body[slot] is None:continue
        if singular in metadata or plural in metadata:continue
        path=getattr(args,flag,None) if flag else None
        if not path:raise ValueError(f'Quoting {slot} requires explicit input_meta; remote media is not downloaded by the CLI')
        descriptor=probe_local_media(path,flag)
        metadata[singular]=descriptor['duration_seconds'] if flag=='audio' else descriptor
    if metadata:quote['input_meta']=metadata
    return quote


def file_to_base64_input(path: str) -> dict:
    file_path = Path(path)
    if not file_path.is_file():
        raise FileNotFoundError(f"File not found: {path}")
    data = base64.b64encode(file_path.read_bytes()).decode("utf-8")
    return {"type": "base64", "data": data}


def file_to_data_url(path: str) -> str:
    file_path = Path(path)
    if not file_path.is_file():
        raise FileNotFoundError(f"File not found: {path}")
    mime_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
    data = base64.b64encode(file_path.read_bytes()).decode("ascii")
    return f"data:{mime_type};base64,{data}"
