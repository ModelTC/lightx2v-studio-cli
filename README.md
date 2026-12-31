# lightx2v-studio-cli

On a server with browser authorization enabled, CLI v0.3.3+ supports lightx2v login. In a headless environment, run lightx2v login --headless --json and show only the URL and short code. After the user approves, run lightx2v login --resume --json in the same environment and against the same origin. Exit code 3 means pending; follow retry_after. Run lightx2v models once connected. CLI credentials last 30 days and are revocable in API Keys. Use lightx2v login --api-key for manual entry.


[中文](README.zh-CN.md)

Command-line client for **LightX2V** — submit, poll, and download AI image/video generation tasks, generate TTS audio, and manage cloned voices via [x2v.light-ai.top](https://x2v.light-ai.top) OpenAPI.

`run --prompt` is required only when the target model requires a prompt. Restoration models can run without a placeholder prompt; the server validates each model’s required fields. CLI 0.3.6 adds `image` and `video` shortcuts, `run --count` for batches, per-image downloads and Chinese and English previews for cloned voices. Model and batch availability depends on the server. CLI 0.3.7 pairs the existing Canvas Skill with `lightx2v-use`. Open a new agent session after installing or updating.

Video generation uses whole seconds for `--duration`; fractional audio duration remains valid for `s2v` quotes. Reported credits come from the server quote, with no fixed API-to-web multiplier assumed.

## Install

The commands below use public main. Check `lightx2v --version`. The two-Skill bundle is available in the 0.3.7 candidate and will appear on main after release.

```bash
curl -fsSL https://raw.githubusercontent.com/ModelTC/lightx2v-studio-cli/main/install.sh | bash
```

Or with pip in a virtual environment

```bash
pip install "git+https://github.com/ModelTC/lightx2v-studio-cli.git"
lightx2v skill install
```

See [cli-install.md](./cli-install.md) for details.

Check or update the installed CLI:

```bash
lightx2v --version
lightx2v update
```

API responses advertise the latest compatible CLI version. Interactive commands show an update reminder at most once every 24 hours; `--json` and `--quiet` output stays unchanged.

## Quick start

```bash
lightx2v login
lightx2v models
lightx2v run t2i/Qwen-Image-2512 --prompt "a cute cat" --shape 512,512 -o out.png
```

MiniMax-H3 uses `resolution_level` to select its output tier. To request 768P,
pass `--resolution-level 768p` explicitly. `--shape` is a low-level custom size
and does not replace the resolution tier:

```bash
lightx2v run t2av/MiniMax-H3 \
  --prompt "A 15-second vertical product film" \
  --aspect-ratio 9:16 \
  --resolution-level 768p \
  --duration 15 \
  -o product.mp4
```

## Voice commands

List built-in TTS voices:

```bash
lightx2v voices --limit 5
```

Generate speech with a built-in voice. Use `voice_type` and `resource_id` from `lightx2v voices` together:

```bash
lightx2v tts \
  --text "Hello from LightX2V." \
  --voice-type zh_female_vv_uranus_bigtts \
  --resource-id seed-tts-2.0 \
  -o speech.mp3
```

Create, save, synthesize with, and delete cloned voices:

```bash
lightx2v voice-clone create ./voice_sample.wav --save-name "My voice"
lightx2v voice-clone list
lightx2v voice-clone tts --speaker-id SPEAKER_ID --text "Hello." -o cloned.wav
lightx2v voice-clone delete SPEAKER_ID
```

In CLI 0.3.6, `voice-clone create` generates Chinese and English fixed previews in sequence before the optional `--save-name` save. Returned `preview_urls` are stored server-side and picked up by a later `save`, which does not synthesize again. Preview failures are reported per language in `preview_errors`; the created speaker ID and optional save are preserved. Preview-only failures do not change a successful create/save exit code. A save failure still returns `save_error` and exit code 1. Do not create another clone to recover a missing preview.

## Canvas commands

```bash
lightx2v canvas list
lightx2v canvas list --page-size 5
lightx2v canvas create --input @workflow.json
lightx2v canvas inputs CANVAS_ID
lightx2v canvas run CANVAS_ID --poll
lightx2v canvas run CANVAS_ID --mode single --node-id NODE_ID --inputs @inputs.json --poll
lightx2v canvas runs CANVAS_ID --status running
lightx2v canvas status CANVAS_ID RUN_ID
lightx2v canvas stream CANVAS_ID RUN_ID
lightx2v canvas outputs CANVAS_ID RUN_ID
lightx2v canvas cancel CANVAS_ID RUN_ID
lightx2v canvas cancel-node CANVAS_ID RUN_ID NODE_ID
```

Call `canvas inputs` before a run to discover required Input node IDs for the selected scope. Run inputs are keyed by those IDs. Text values can be passed through `--inputs`; local image, audio, and video files can be bound with `--input-file NODE_ID=PATH` and are converted to data URLs automatically.

```json
{
  "prompt_input": "A concise product tagline"
}
```

```bash
lightx2v canvas run CANVAS_ID \
  --inputs @inputs.json \
  --input-file image_input=./product.png \
  --poll
```

Use `canvas stream` for server-sent `run_status` and `run_outputs` events, or use `status` for polling. `outputs` returns `pending: true` until the run reaches a terminal state.

Digital-human canvas example:

```bash
cat > inputs.json <<'JSON'
{
  "script_input": "Hello, I am a LightX2V digital human."
}
JSON

lightx2v canvas run CANVAS_ID \
  --inputs @inputs.json \
  --input-file portrait_input=./portrait.png \
  --poll

lightx2v canvas outputs CANVAS_ID RUN_ID
```

## Agent Skills

The install script and `lightx2v update` sync both Skills to `~/.agents/skills`.
Direct pip, pipx and wheel installs include the same files. Run `lightx2v skill install` once after each direct install or upgrade to make them available to the agent.

- Ask “Use LightX2V to compare two video models and show prices without generating.” Codex can select [lightx2v-use](skills/lightx2v-use/SKILL.md) automatically. You can also select `$lightx2v-use` explicitly. Selection does not approve uploads or paid runs.
- Use `$lightx2v-canvas` for [command help, automation and Canvas operations](skills/lightx2v-canvas/SKILL.md).
- The optional Studio plugin routes `@LightX2V Studio` to the local creative Skill when available. Update previous plugins to 0.3.0-rc.3 before switching to this CLI. The old internal plugin shortcut is now `$lightx2v-studio:studio-entry`. Removing the plugin leaves CLI discovery intact.

For a different root, use `lightx2v skill install --dir PATH --json` or set `LIGHTX2V_SKILL_DIR` consistently. Choose one root. The `skills` array reports both results. Legacy top-level fields describe Canvas. The sync runs offline, preserves login data and does not change Codex configuration. A local edit or conflict blocks both replacements. Back up the affected directory, move it aside, then run the command again. The CLI package may already have been updated.

The [Chinese guide](README.zh-CN.md) covers CLI 0.3.7 (candidate revision 2026-12-31-r2). The [Feishu tutorial](https://my.feishu.cn/wiki/P7e4wqY1uie5kAklYlncbxckn8b) sync is pending.

Maintainers generate `skills/` from [ModelTC/LightX2V-Skills](https://github.com/ModelTC/LightX2V-Skills). See the [release checklist](release-checklist.md). Installation and builds need no extra repository.

## Links

- Platform: https://x2v.light-ai.top
- API docs: https://x2v.light-ai.top/api-docs
- OpenAPI: https://x2v.light-ai.top/openapi.json

## License

MIT

## Public Canvas for external agents (0.3.0)

Requires a public-canvas-v1 server with public admission enabled, a valid API Key and Canvas entitlement. No Cookie, chat session or Agent Worker. Runs use API billing and invocation authorization; quote is read-only.

```bash
lightx2v doctor --json
lightx2v canvas create --name "Agent canvas" --operation-id canvas-001 --json
lightx2v canvas use CANVAS_ID --json
lightx2v canvas capabilities --json
lightx2v canvas upload --file ./reference.png --operation-id upload-001 --json
lightx2v canvas node create --tool-id text-document --body "Prompt" --operation-id text-001 --json
lightx2v canvas edit --input @ops.json --operation-id graph-001 --json
lightx2v canvas script read SCRIPT_NODE_ID --section shots --json
lightx2v canvas script preview --input @preview.json --json
lightx2v canvas script create-group --input @create-group.json --operation-id shot-group-001 --json
lightx2v canvas quote CANVAS_ID --mode single --node-id NODE_ID --json
lightx2v canvas run CANVAS_ID --mode single --node-id NODE_ID --operation-id run-001 --json
lightx2v canvas operation get CANVAS_ID run-001 --kind run --json
lightx2v canvas wait CANVAS_ID RUN_ID --until outputs --json
lightx2v canvas download CANVAS_ID --run-id RUN_ID -o ./delivery --zip --json
```

If canvas creation times out, repeat the original `canvas create` command with
the same operation ID, name, and description. The recovery file records the
original values. An accepted request returns the same canvas ID.

All edit transports use `operation_id`. Recovery uses one endpoint:
`GET /api/v1/workflow/{workflow_id}/operations/{operation_id}`, with
`kind=edit|text|upload|run|sync`. For text, the CLI reads the original
`client_id` from its request journal. Preparation is not a saved edit;
confirm `phase=committed` and `saved=true`. Old recovery URLs and the
`mutation_id` HTTP field are removed; update the service and CLI together.

Node, connection and group commands are listed by `lightx2v canvas --help`; capabilities.edit_schema is the authoritative batch schema, including @item_id references. Read content/configuration on demand.

New commands support --json; stdout is JSON and recovery identity goes to stderr. Original requests are saved before submission in the nearest .lightx2v/operations/; context stores service/account/workflow, never the Key. Recover unknown results with the same ID and payload, never a new ID. Exit 4 means unknown, 3 wait timeout, 2 invalid arguments, 1 definitive failure. Ctrl-C stops observation only; cancel explicitly. quote complete=false means incomplete pricing. Download selects the exact run, returns nonzero on partial failure and never overwrites existing files.

Legacy `canvas create --input` retains JSON-create semantics; the new --name path provides operation identity/idempotency.

[External agent skill](skills/lightx2v-canvas/SKILL.md). Isolated executor tests and one authorized development-8081 real-provider image generation/cancellation have passed (gpt-image-2.5-flare). Package publication and production activation have not occurred; this is not verification of every provider/model.


For public run/quote commands, pair `--node-id` with `--mode single` (or downstream/upstream). The default full mode with a node scope is rejected as an argument error to prevent unintended whole-canvas execution.

## Self-describing Script authoring

No basic/product skill is required. These read-only commands query the authenticated server contract without a canvas context:

```bash
lightx2v canvas script schema --json
lightx2v canvas script schema --section anchors --json
lightx2v canvas script schema --field anchors.variant_of --json
lightx2v canvas script schema --section shots --json
lightx2v canvas script examples --case create-script --json
lightx2v canvas script examples --case create-script --payload-only > create.json
lightx2v canvas script guide --topic anchor-prompts --json
lightx2v canvas script examples --case anchor-prompts --json
lightx2v canvas script guide --topic preflight --json
```

The default response is a section catalogue. Field/section responses derive types, defaults and required fields from the current backend model, with authoring semantics and service-maintained field notes. Examples include explicit replacement instructions for runtime identities and owned media. Variants inherit their base voice by default unless they already contain explicit local voice settings. Set voice_source to inherit/independent to choose explicitly, or voice_enabled=false to disable voice. One shot record represents a generated video clip and may contain multiple camera shots. Read the preflight guide and inspect actual prompts, references, issues and review flags before saving groups. Saving does not run generation. Servers without discovery return an explicit upgrade error rather than silently guessing a schema.

```bash
lightx2v canvas script examples --case reuse-scene-layout --json
```

For consecutive clips in one location, establish a shared blocking/layout image at the first clip and adopt the same exact ref on a separate visual-reference record per clip. Follow each returned revision. Video groups automatically consume adopted images. Layout references do not imply an exact first-frame binding.


### Script operation discovery

Query live request schemas before writing Script records. Public actions share the server Canvas contracts.

```bash
lightx2v canvas script schema --action edit
lightx2v canvas script schema --action prepare-anchors
lightx2v canvas script examples --case edit-record --payload-only
lightx2v canvas script edit --canvas-id CANVAS_ID --input @edit.json --operation-id edit-v1
lightx2v canvas script sync-anchors --canvas-id CANVAS_ID --input @sync.json --operation-id sync-v1
lightx2v canvas operation get sync-v1 --canvas-id CANVAS_ID --kind sync
```

Additional actions include prompts and select-output. Use schema --action ACTION and examples --case ACTION for exact payloads. Read sections include subjects, outputs, media_sources and production. Reads default to compact summaries. Request details by stable ID and pin document pagination to revision. For Script prompts, use mode=options to list full-reference generation_models. Use mode=optimize with generation_model set to an available ID with a preset_id. Compose remains deterministic. Both return candidates without saving or starting video generation. See canvas script examples --case prompts. Saving groups does not start media generation. Reuse the original operation ID and payload for recovery. A new sync operation observes newly available results.

Since 0.3.4, the CLI uses `lightx2v canvas` throughout help, completion and examples. The previous command spelling remains a hidden compatibility alias. API routes and response keys retain their existing protocol names.

Canvas editing uses `POST /api/v1/workflow/{workflow_id}/edit` with `kind: "intent"`. This command requires a compatible server; existing commands and operation journals are unchanged.


Document runs reuse existing bodies. With a compatible server, a document with a local prompt and an empty body generates within the selected scope. Use `canvas quote` and `canvas run` with `--mode single --node-id DOCUMENT_ID --intent generate-document` to explicitly regenerate an existing body; keep the same operation ID on retries. See section 10.5 of the Chinese guide, revision 2026-12-18-r1, synchronized with Feishu.

## CLI 0.3.4 test snapshot: discovery and recovery

`lightx2v models --task i2v --model-cls MODEL --stage single_stage --json` reads the server's live specifications. Without `--task`, `models` retains the catalog behavior. The CLI does not duplicate model constraints or defaults.

`canvas group list/get` accept `--limit` and `--cursor`. Continue with the returned `next_cursor` and the same selection; restart on a stale snapshot. `canvas nodes` defaults to the lightweight nodes view. Node detail includes supplied through `--input` are preserved unless `--include` is explicitly passed.

For `run --quote` with local image/video/audio flags, install FFmpeg (`ffprobe` on PATH), or supply accurate `input_meta` in `--input`. Quote requests contain metadata only; submission retains the actual media. Remote references/base64 and last-frame inputs require explicit metadata. This command quotes and then submits; it is not a quote-only operation.

Transport errors return nonzero status and `connection_unavailable` in JSON mode. They do not prove a paid submission was rejected: recover the original operation/task before resubmitting. These behaviors belong to the development snapshot, not a claim of a public software release.

## Update notifications

Business API responses advertise the latest CLI version. Model, task and Canvas commands reuse those headers; no extra update request is made. Notifications are written to stderr at most once per installed/target version per 24 hours. JSON mode (and JSON-only public Canvas commands) emits a single JSON record with `type=update_available`, `current_version`, `latest_version`, `minimum_version`, `requires_update`, and `update_command`. Stdout business JSON/event streams and exit codes are unchanged; agents must read stderr separately. Quiet mode suppresses notices. There is no idle push or automatic upgrade.

Run `lightx2v update` only after reporting the update to the user. The updater requires Bash; Windows users without Bash should update with their original pip/pipx installation method. Development wheels must be replaced with a newer supplied wheel rather than the public updater. See [release-checklist.md](release-checklist.md) before announcing a version on the server.

## Where generation prompts belong

The development CLI supports repeatable `--from-node NODE_ID` and `--from-group GROUP_ID` on `canvas node create` with a compatible server. The server expands groups recursively in canvas order, infers input ports, and saves the node and its connections together. Explicit `inputs` remain available for named roles such as first and last frames. Run the saved node separately.

The development CLI also supports `--prompt` and `--prompt-file` on node create/update. On image editing and omni-reference video nodes, quoted `@"node name"` or `@"node ID"` mentions bind to existing connected media. Use `--from-stdin` to consume complete same-canvas node query results or saved single-node receipts. `canvas context` shows binding provenance, `canvas unuse` clears the local binding, and `canvas video upscale NODE_ID` saves a linked upscale node without running it.

For image editing and omni-reference video, connect each intended reference image and mention it in the prompt by default. Specify its role even for a single image. Replace each placeholder in both places with the same actual node ID. Use a new operation ID for a new edit.

```bash
lightx2v canvas node create --tool-id video-gen-ref-with-audio --from-node PERSON_ID --from-node SCENE_ID --prompt '让 @"PERSON_ID" 中的人物走进 @"SCENE_ID" 中的街道。' --operation-id shot-001 --json
```

For ordinary image/video/audio generation without named references, store the prompt directly on the generation node using `canvas node create --text-inputs '{"in-text":"..."}'`. This appears in the prompt composer below that node. For an existing node, read and edit with `canvas text get/edit NODE_ID --kind prompt`; `--kind document` edits a document body instead. Create a separate text node only for shared inputs, independently maintained documents, or an explicit user request. Preserve existing connected workflows. Script anchors and shots retain their own declared prompt fields and group-creation flow.

Bundled references cover built-in TTS, cloned voices and multi-person digital humans (masks, full-timeline role tracks and reviewed bindings). Legacy workflow/API guides are not bundled; Canvas uses its live capabilities.

### Audio result detection

`lightx2v result TASK_ID` selects an available `output_audio` for audio-only successful tasks, alongside the existing image/video detection. `--name output_audio` remains an explicit override. Use the actual original format when naming a downloaded file. This fix passed 27 focused/adjacent tests and a real audio download; it is not a package-release announcement. The corresponding Chinese guide and Feishu instructions are synchronized in revision 2026-12-18-r1.


Local quote duration correction (2026-12-08, working tree only): local video/audio quotes prefer container duration to match submission billing when an audio tail extends beyond the video stream. Stream duration remains the fallback when container duration is absent. The Feishu explanation is included in revision 2026-12-18-r1.


### Clone reference uploads (2026-12-08-r4 candidate)

`voice-clone create` sends known reference audio with its audio MIME type; M4A uses `audio/mp4` across platform MIME databases. It preserves the source bytes and authentication. The source fix is merged into main. The reference-format guidance is included in Chinese/Feishu revision 2026-12-18-r1. The existing clone HTTP endpoints are now included in the development server OpenAPI and bilingual Voice API guide, including reference analysis, creation, save/list, synthesis, rename, preview and deletion. New clones use server-selected Fish S2; do not send provider selection. Reference language defaults to auto. API documentation deployment does not publish a new CLI package.

### 2026-12-09 digital-human caption delivery candidate

For `run` with `caption_config.enabled: true` on a digital-human task, the CLI waits for the rendered captions before returning the URL or saving the video. The original `--timeout` also covers this wait. If it expires, keep the task ID and retrieve the captioned version with `lightx2v result <task_id> --name subtitle_output_video`.

### Studio shortcuts (CLI 0.3.6)

Use `lightx2v image --help` and `lightx2v video --help`. Defaults follow the live Studio catalog. Video defaults to audio-capable models and checks silent video when no audio-capable model is listed for the input. Pin a model with `--model` to prevent substitution. The `--quote` flag quotes **and submits**.

### Batch generation (CLI 0.3.6, requires server support)

Use `run t2i/Qwen-Image-2512 --prompt "coast" --count 3 --no-download` to quote and submit a paid batch. Counts range from 1 to 4. MJ requires 4 and bills one execution. Video availability is model-specific. Use stored media references and reuse `--request-id` only for identical submissions. After timeout use `result <batch_id> --batch` for links, add `-o image.png` for numbered downloads or `--position 2 -o second.png` for one output.
