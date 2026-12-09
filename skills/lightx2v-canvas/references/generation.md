# Standalone generation and voice

Use this reference when the user requests one standalone task rather than a saved Canvas.
Installation, login, generation approval and recovery rules in SKILL.md still apply.

- Read `lightx2v models --json` for actual task/model IDs. Query
  `lightx2v models --task TASK --model-cls MODEL --json` for current specifications.
  Do not infer available models or pricing from examples.
- Run `lightx2v run --help` for supported flags. `run` submits, polls and downloads;
  `run --quote` quotes **and submits**, and is not a read-only price query.
- Supply a complete prompt only when the model requires one. Restoration models
  must not receive a fabricated placeholder merely to satisfy the CLI.
- `--image`, `--video`, `--audio` bind local media. `--input @request.json`
  supplies additional model fields. Validate actual mode/reference constraints.
- Use whole seconds for video `--duration`. For MiniMax-H3 choose the advertised
  `--resolution-level`; custom pixel shape does not replace that tier.
- Local quote metadata can use ffprobe. If unavailable or media is remote,
  supply accurate `input_meta`; do not invent dimensions or audio duration.
- Retain returned task/run IDs. Use `query TASK_ID` and `result TASK_ID -o FILE`
  to recover; a timeout does not authorize another paid submission.
- Query `lightx2v voices --json` and keep voice_type/resource_id from the same row.
  `lightx2v tts --text TEXT --voice-type VOICE --resource-id RESOURCE -o speech.mp3`
  generates paid speech; it is not a readiness check.
- Cloned voices use `voice-clone create/list/tts/delete`; read the relevant
  `--help` before use. Voice upload, generation or deletion requires the user's
  corresponding request. Reuse existing voices and references when appropriate.
- Multi-person lip-sync requires a verified person/mask/voice-track mapping.
  Do not infer which visible person owns a voice; confirm uncertain mappings
  before quoting or generating.
- Treat CDN/signed media URLs as temporary. Do not forward API keys to downloads
  or unrelated hosts. Inspect the requested outputs and report failed/unavailable
  parts instead of treating admission or a URL alone as a completed deliverable.

For detailed TTS and voice cloning, read [voice-tts.md](voice-tts.md). For several visible people, read [s2v-multi.md](s2v-multi.md) before preparing a request.

### Video dubbing and lip sync

Use the service model spec to check availability and target language codes.
To translate a video's dialogue, run `lightx2v run dub/LightDubber --video source.mp4 --target-language ja -o dubbed.mp4`. Omit `--source-language` for automatic detection.

For multiple versions, run `lightx2v run dub/LightDubber --video source.mp4 --target-language ja,ko,es --output-dir ./dubbed`. Each language receives its own task ID and output file. With `--json`, the final record lists each language under `result.items`. After a partial failure, keep the accepted task IDs and retry only rejected languages. Check task history before retrying an uncertain submission.
Set `sync_lips` to false for translated audio with the original picture.
Retrieve the translation subtitles with `lightx2v result TASK_ID --name output_subtitles -o translated.srt`.
For standalone lip sync with an existing soundtrack, use `lightx2v run s2v/TBDub --video source.mp4 --audio target.wav -o synced.mp4`. Both inputs must have matching durations within 0.2 seconds.
