# LightX2V CLI install

On a server with browser authorization enabled, CLI v0.3.3+ supports lightx2v login. In a headless environment, run lightx2v login --headless --json and show only the URL and short code. After the user approves, run lightx2v login --resume --json in the same environment and against the same origin. Exit code 3 means pending; follow retry_after. Run lightx2v models once connected. CLI credentials last 30 days and are revocable in API Keys. Use lightx2v login --api-key for manual entry.


The CLI is published from this repo. **LightX2V-Deploy is internal and not required.**

## Prerequisites

- Python 3.10+
- `pip` or `pipx`
- Optional: FFmpeg with `ffprobe` on PATH for automatic local-media metadata in `run --quote`. Without it, supply accurate `input_meta` in `--input`. Ordinary CLI commands do not require FFmpeg.

## Option 1: install script (recommended)

```bash
curl -fsSL https://raw.githubusercontent.com/ModelTC/lightx2v-studio-cli/main/install.sh | bash
```

## Option 2: pip from GitHub

```bash
pip install --upgrade pip
pip install "git+https://github.com/ModelTC/lightx2v-studio-cli.git"
```

With pipx (isolated env):

```bash
pipx install "git+https://github.com/ModelTC/lightx2v-studio-cli.git"
```

## Option 3: local development

```bash
git clone https://github.com/ModelTC/lightx2v-studio-cli.git
cd lightx2v-studio-cli
pip install -e .
```

## Bundled Agent Skill

The recommended install script and `lightx2v update` also synchronize the version-matched bundled Skill. After direct pip/pipx installation or upgrade, run `lightx2v skill install`. Default: `~/.agents/skills/lightx2v-canvas`; use `--dir PATH` or `LIGHTX2V_SKILL_DIR` for another skills root. Existing local modifications are preserved with an error. No separate Skills repository is needed.

## Configure

```bash
lightx2v login
```

Or environment variables:

```bash
export LIGHTX2V_BASE_URL="https://x2v.light-ai.top"
export LIGHTX2V_API_KEY="apikey_xxxxxxxx"
```

Get an API key at https://x2v.light-ai.top (user menu → API Key).

## Verify

```bash
lightx2v --help
lightx2v models
```

## Shell completion

```bash
eval "$(lightx2v completion bash)"
eval "$(lightx2v completion zsh)"
```

Since 0.3.4, the CLI uses `lightx2v canvas` throughout help, completion and examples. The previous command spelling remains a hidden compatibility alias. API routes and response keys retain their existing protocol names.

## Update notifications

Business API responses advertise the latest CLI version. Model, task and Canvas commands reuse those headers; no extra update request is made. Notifications are written to stderr at most once per installed/target version per 24 hours. JSON mode (and JSON-only public Canvas commands) emits a single JSON record with `type=update_available`, `current_version`, `latest_version`, `minimum_version`, `requires_update`, and `update_command`. Stdout business JSON/event streams and exit codes are unchanged; agents must read stderr separately. Quiet mode suppresses notices. There is no idle push or automatic upgrade.

Run `lightx2v update` only after reporting the update to the user. The updater requires Bash; Windows users without Bash should update with their original pip/pipx installation method. Development wheels must be replaced with a newer supplied wheel rather than the public updater. See [release-checklist.md](release-checklist.md) before announcing a version on the server.

## Where generation prompts belong

For ordinary image/video/audio generation, store the prompt directly on the generation node using `canvas node create --text-inputs '{"in-text":"..."}'`. This appears in the prompt composer below that node. For an existing node, read and edit with `canvas text get/edit NODE_ID --kind prompt`; `--kind document` edits a document body instead. Create a separate text node only for shared inputs, independently maintained documents, or an explicit user request. Preserve existing connected workflows. Script anchors and shots retain their own declared prompt fields and group-creation flow.
