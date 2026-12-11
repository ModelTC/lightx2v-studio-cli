#!/usr/bin/env bash
set -euo pipefail

# Install/update the CLI and its version-matched Skill together.
REPO_URL="${LIGHTX2V_CLI_REPO:-https://github.com/ModelTC/lightx2v-studio-cli.git}"
PIP_SPEC="git+${REPO_URL}"

echo "Installing lightx2v CLI and bundled Skill from ${REPO_URL}..."
if command -v pipx >/dev/null 2>&1; then
  pipx install --force "${PIP_SPEC}" || pipx install --force "lightx2v-cli @ ${PIP_SPEC}"
elif command -v pip3 >/dev/null 2>&1; then
  pip3 install --user --upgrade "${PIP_SPEC}"
elif command -v pip >/dev/null 2>&1; then
  pip install --user --upgrade "${PIP_SPEC}"
else
  echo "Error: Python 3.10+ with pip or pipx is required." >&2
  exit 1
fi

CLI_BIN="$(command -v lightx2v || true)"
if [[ -z "${CLI_BIN}" && -n "${PIPX_BIN_DIR:-}" && -x "${PIPX_BIN_DIR}/lightx2v" ]]; then
  CLI_BIN="${PIPX_BIN_DIR}/lightx2v"
fi
if [[ -z "${CLI_BIN}" && -x "${HOME}/.local/bin/lightx2v" ]]; then
  CLI_BIN="${HOME}/.local/bin/lightx2v"
fi
if [[ -z "${CLI_BIN}" ]]; then
  echo "CLI installed, but executable is not on PATH. Add its bin directory, then run: lightx2v skill install" >&2
  exit 1
fi

"${CLI_BIN}" --version
"${CLI_BIN}" skill install
echo "CLI and Skill installed. Run: lightx2v login"
