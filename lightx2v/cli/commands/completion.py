from __future__ import annotations

import argparse
import sys

_SUBCOMMANDS = [
    "login",
    "models",
    "image",
    "video",
    "run",
    "query",
    "list",
    "cancel",
    "resume",
    "delete",
    "result",
    "voices",
    "tts",
    "voice-clone",
    "canvas",
    "doctor",
    "update",
    "skill",
    "completion",
]

_TASK_TYPES = ["s2v", "t2v", "i2v", "flf2v", "t2av", "i2av", "ref2av", "vsr", "animate", "t2i", "i2i"]


def add_parser(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("completion", help="Print shell completion script")
    parser.add_argument("shell", choices=["bash", "zsh"], help="Shell type")
    parser.set_defaults(handler=handle)


def _bash_script() -> str:
    cmds = " ".join(_SUBCOMMANDS)
    tasks = " ".join(_TASK_TYPES)
    return f"""# LightX2V CLI bash completion
_lightx2v_completions() {{
  local cur prev
  cur="${{COMP_WORDS[COMP_CWORD]}}"
  prev="${{COMP_WORDS[COMP_CWORD-1]}}"
  if [[ ${{COMP_CWORD}} -eq 1 ]]; then
    COMPREPLY=( $(compgen -W "{cmds}" -- "$cur") )
    return 0
  fi
  case "${{COMP_WORDS[1]}}" in
    image)
      COMPREPLY=( $(compgen -W "--model --prompt --image --shape --resolution-level --aspect-ratio --quote --json --quiet --no-download --no-spinner --timeout --poll-interval --output" -- "$cur") )
      ;;
    video)
      COMPREPLY=( $(compgen -W "--model --prompt --first-frame --last-frame --reference --duration --shape --resolution-level --aspect-ratio --quote --json --quiet --no-download --no-spinner --timeout --poll-interval --output" -- "$cur") )
      ;;
    run)
      if [[ "$cur" == *"/"* ]] || [[ "$prev" == "run" ]]; then
        COMPREPLY=( $(compgen -W "{' '.join(f'{t}/' for t in _TASK_TYPES)}" -- "$cur") )
      fi
      COMPREPLY+=( $(compgen -W "--input --prompt --image --video --audio --shape --resolution-level --aspect-ratio --duration --vsr-preset --vsr-input-slot -o --quote --json -q" -- "$cur") )
      ;;
    list)
      COMPREPLY=( $(compgen -W "--status --page --page-size --json -q" -- "$cur") )
      ;;
    query|cancel|resume|delete|result)
      COMPREPLY=( $(compgen -W "--json -q" -- "$cur") )
      ;;
    models)
      COMPREPLY=( $(compgen -W "--json --task --model-cls --stage" -- "$cur") )
      ;;
    login)
      COMPREPLY=( $(compgen -W "--base-url --language --api-key --headless --resume --json" -- "$cur") )
      ;;
    canvas|workflow)
      if [[ ${{COMP_CWORD}} -eq 2 ]]; then
        COMPREPLY=( $(compgen -W "list get inputs create use context unuse video capabilities nodes edit rename delete upload node connect disconnect reorder-inputs group text script quote run runs status stream outputs wait download operation cancel cancel-node" -- "$cur") )
      else
        COMPREPLY=( $(compgen -W "--canvas-id --operation-id --version --input --file --tool-id --from-node --from-group --from-stdin --prompt --prompt-file --preset --recursive --name --body --group-id --limit --cursor --until --run-id --zip --public --search --page --page-size --mode --node-id --no-include-upstream --inputs --input-file --save-as-default --poll --poll-interval --timeout --status --json -q" -- "$cur") )
      fi
      ;;
    completion)
      COMPREPLY=( $(compgen -W "bash zsh" -- "$cur") )
      ;;
  esac
}}
complete -F _lightx2v_completions lightx2v
"""


def _zsh_script() -> str:
    cmds = " ".join(_SUBCOMMANDS)
    return f"""#compdef lightx2v
_lightx2v() {{
  local -a commands
  commands=(
    'login:Save API key'
    'models:List models or query live specifications'
    'image:Generate or edit an image'
    'video:Generate a video'
    'run:Submit and download'
    'query:Query task'
    'list:List tasks'
    'cancel:Cancel task'
    'resume:Resume task'
    'delete:Delete task'
    'result:Get result URL'
    'canvas:Create, edit, run, and inspect canvases'
    'voices:List built-in voices'
    'tts:Synthesize speech'
    'voice-clone:Manage cloned voices'
    'doctor:Check Canvas readiness'
    'update:Update the LightX2V CLI'
    'completion:Shell completion'
  )
  if (( CURRENT == 2 )); then
    _describe 'command' commands
    return
  fi
  case $words[2] in
    image) _values 'options' --model --prompt --image --shape --resolution-level --aspect-ratio --quote --json --quiet --no-download --no-spinner --timeout --poll-interval --output ;;
    video) _values 'options' --model --prompt --first-frame --last-frame --reference --duration --shape --resolution-level --aspect-ratio --quote --json --quiet --no-download --no-spinner --timeout --poll-interval --output ;;
    run) _arguments '*: :(t2i/Qwen-Image-2512 t2v/Wan2.2_T2V_A14B_distilled i2v/Wan2.2_I2V_A14B_distilled)' ;;
    canvas|workflow)
      if (( CURRENT == 3 )); then
        _values 'canvas command' list get inputs create use context unuse video capabilities nodes edit rename delete upload node connect disconnect reorder-inputs group text script quote run runs status stream outputs wait download operation cancel cancel-node
      fi
      ;;
    completion) _arguments '1: :(bash zsh)' ;;
  esac
}}
_lightx2v "$@"
"""


def handle(args: argparse.Namespace) -> int:
    script = _bash_script() if args.shell == "bash" else _zsh_script()
    sys.stdout.write(script)
    return 0
