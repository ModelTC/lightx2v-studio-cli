---
name: lightx2v-canvas
description: Use the LightX2V CLI for images, video, speech, cloned voices and owned Canvas editing, scripts, anchors and recoverable generation from an external agent.
---

# LightX2V CLI and Canvas

This Skill is bundled with the CLI and uses its public interfaces. Check the installed version with lightx2v --version after installation or an update. Install/update this exact bundled copy with lightx2v skill install; do not fetch a separate Skills repository.

## Read the relevant reference

- Standalone generation and media inputs: [generation](references/generation.md).
- Built-in TTS, cloning, saved voices and speech troubleshooting: [voice and TTS](references/voice-tts.md).
- Several visible people, even when only one should speak: read the complete [multi-person S2V procedure](references/s2v-multi.md) before preparing a request.

## Login and readiness

On a server with browser authorization enabled, CLI v0.3.3+ supports lightx2v login. In a headless environment, run lightx2v login --headless --json and show only the URL and short code. After the user approves, run lightx2v login --resume --json in the same environment and against the same origin. Exit code 3 means pending; follow retry_after. Run lightx2v models once connected. CLI credentials last 30 days and are revocable in API Keys. On HTTP 401, repeat browser authorization. Use lightx2v login --api-key only when the service explicitly reports that browser authorization is unsupported, or the user chooses manual Key entry. A failed doctor request or connectivity check alone is not that evidence.


Use the installed `lightx2v` CLI (0.3.4 or compatible) and configured API Key/base URL. Do not read or print secret configuration. No Cookie, chat session or Agent Worker is needed.

Run `lightx2v doctor --json` first. Check protocol=public-canvas-v1, deployment enabled, account_allowed. If unsupported, report the missing capability; do not fall back to browser cookies or whole-graph replacement.

For ordinary image/video/audio generation, put the complete prompt on the generation node itself, in its composer below the node. On create use --text-inputs '{"in-text":"..."}'; on an existing node first read canvas text get NODE_ID --kind prompt --json, then use canvas text edit NODE_ID --kind prompt with an anchored edit (or an intentional source replacement). Do not create a separate "complete prompt" text-document node just to feed a single generator. A separate text node is only for multi-node shared input, an independently maintained document, or an explicit user request. Do not automatically move existing text or disconnect existing sources. Script anchors/shots still use description, voice_prompt, video_prompt and the existing Script group-creation flow. --kind document is for document body, not a generator's local prompt.

Create an empty canvas with `canvas create --name NAME --operation-id ID --json`, then `canvas use CANVAS_ID --json` for project context. `canvas capabilities --json` returns live tools/models/parameters/ports and edit_schema; use it rather than remembered model IDs or a copied whitelist. Search with `canvas nodes`; retain stable IDs, not names, for writes. `node get ID --include content` reads text bodies explicitly. For a Script use `canvas script read NODE_ID --section shots --json`. Keep the returned `revision` for subsequent pages (`--revision REV --offset NEXT_OFFSET`). Use `--view detail` or repeated `--id ID` to retrieve full records; `--section anchors` selects the anchors.

Before writing anchor prompts, run `canvas script guide --topic anchor-prompts --json`. It returns writing guidance and complete examples for character, scene, prop and voice anchors. Write the image prompt in `description`; use `voice_prompt` for the voice identity and the exact sample words when generating reference audio. Reuse sufficient existing assets and choose views based on what later clips show.

Preview a pinned revision with `canvas script preview --input @preview.json`, supplying `stage=video` and target shot IDs. Review the resolved video prompt and ordered anchor inputs. Send the same request with `preview_digest` and `preview_shots` (the returned `shot_digests`) to `canvas script create-group --input @create.json --operation-id ID`. This saves video nodes, edges and the group. Read the original receipt with `canvas operation get`.

Use `canvas upload --file PATH --operation-id ID --json` for local images/video/audio. Connect returned input IDs separately. `canvas edit --input @ops.json --operation-id ID --json` is the atomic typed batch; @item_id references earlier created items. A Script creation receipt includes `script_documents` with the saved node and revision, production registration, and connected source node IDs. Node/connection/group convenience commands convert to this same contract. Use `--help` for exact flags. Do not write task state, runtime metadata, authors or past artifacts.

For every change/run, retain one operation ID and original payload. CLI journals them before sending in .lightx2v/operations/. If canvas creation returns exit 4 (unknown), repeat the original canvas create command with the same operation ID, name, and description. For an edit, upload, or run, query `canvas operation get CANVAS_ID OP_ID --kind edit|upload|run --json` or retry the identical request. Never rotate ID or version after timeout. Explicit conflicts need a fresh read and intentional new edit, not silent overwrite. saved/bound confirms graph publication; upload_persisted alone does not. accepted means run admission only.

`canvas quote CANVAS_ID ... --json` observes API fees; complete=false means partial quote, not a free remainder. A run invokes paid API generation under existing account authorization. Submit only within the user's requested scope; CLI does not add human approval. `canvas run CANVAS_ID --mode single --node-id ID --operation-id ID --json` returns run_id. `wait CANVAS_ID RUN_ID --until outputs --json` observes that run. Exit 3 means local wait timed out; Ctrl-C stops observation, not server execution. Cancel explicitly with `canvas cancel CANVAS_ID RUN_ID`.

Download with `canvas download CANVAS_ID --run-id RUN_ID -o DIR --zip --json`. Select exact node/group IDs when needed. Inspect complete/failures and manifest SHA256. Deliver only readable outputs, and distinguish completed, failed, cancelled and unavailable. Do not substitute the node's newer selected artifact for the requested run. Never attach the platform Key to CDN/third-party media requests; use the CLI download implementation.

CLI 0.3.4 uses `lightx2v canvas` throughout help, completion and examples. The previous command spelling remains a hidden compatibility alias. API routes and response keys retain their existing protocol names.

Watch stderr separately from stdout. CLI update notifications are single JSON records with `type=update_available`; stdout remains the business result or event stream. Report available/incompatible versions to the user, and update only under their instruction. An update notice does not prove the operation failed and never authorizes retrying a paid operation. `--quiet` suppresses notices. Notifications require a request to a server advertising a newer version; silence does not prove the CLI is current. Do not use the public updater to replace an unpublished development wheel.
