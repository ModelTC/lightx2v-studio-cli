#!/usr/bin/env bash
set -euo pipefail

# Install/update the CLI and its version-matched Skills together.
REPO_URL="${LIGHTX2V_CLI_REPO:-https://github.com/ModelTC/lightx2v-studio-cli.git}"
PIP_SPEC="git+${REPO_URL}"

echo "Installing lightx2v CLI with lightx2v-use and lightx2v-canvas from ${REPO_URL}..."
if command -v pipx >/dev/null 2>&1; then
  pipx install --force "${PIP_SPEC}" || pipx install --force "lightx2v-cli @ ${PIP_SPEC}"
  CLI_BIN="${PIPX_BIN_DIR:-${HOME}/.local/bin}/lightx2v"
else
  USER_BIN=""
  if [[ -n "${VIRTUAL_ENV:-}" && -x "${VIRTUAL_ENV}/bin/python" ]]; then
    "${VIRTUAL_ENV}/bin/python" -m pip install --upgrade "${PIP_SPEC}"
    USER_BIN="${VIRTUAL_ENV}/bin"
  elif command -v python3 >/dev/null 2>&1 && python3 -m pip --version >/dev/null 2>&1; then
    python3 -m pip install --user --upgrade "${PIP_SPEC}"
    USER_BIN="$(python3 -I -c 'import sysconfig; print(sysconfig.get_path("scripts", sysconfig.get_preferred_scheme("user")))')"
  elif command -v pip3 >/dev/null 2>&1; then
    pip3 install --user --upgrade "${PIP_SPEC}"
  elif command -v pip >/dev/null 2>&1; then
    pip install --user --upgrade "${PIP_SPEC}"
  else
    echo "Error: Python 3.10+ with pip or pipx is required." >&2
    exit 1
  fi
  CLI_BIN="${USER_BIN:-${HOME}/.local/bin}/lightx2v"
fi

# Prefer the copy just installed over an older CLI in the active environment.
if [[ ! -x "${CLI_BIN}" ]]; then
  CLI_BIN="$(command -v lightx2v || true)"
fi
if [[ -z "${CLI_BIN}" ]]; then
  echo "CLI installed, but executable is not on PATH. Add its bin directory, then run: lightx2v skill install" >&2
  exit 1
fi

"${CLI_BIN}" --version
"${CLI_BIN}" skill install
echo "CLI and both Skills installed. Run: lightx2v login"
