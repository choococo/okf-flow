#!/usr/bin/env bash
set -euo pipefail

# Multi-platform installer for okf-flow
# Supports: agents (.agents/skills), claude, codex, antigravity, workbuddy, codebuddy, zcode, all

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILLS_SRC="${SCRIPT_DIR}/skills"

TARGET="agents"
SCOPE="global"
MODE="symlink"
PROJECT_DIR="$(pwd)"
DRY_RUN=0
UNINSTALL=0
WITH_OKF_SKILL=0

usage() {
  cat <<'EOF'
Usage: ./install.sh [options]

Options:
  --target <name>       Target platform(s): agents (default), claude, codex,
                        antigravity, workbuddy, codebuddy, zcode, all
  --scope <scope>       Installation scope: global (default) or project
  --project-dir <dir>   Project root when --scope project (default: cwd)
  --mode <mode>         Install method: symlink (default) or copy
  --with-okf-skill      Also install okf-skill if not already present (for full OKF brain loop)
  --uninstall           Remove installed okf-flow / flow-* skills from target(s)
  --print-rule          Print the AGENTS.md / CLAUDE.md auto-collaboration rule snippet and exit
  --dry-run             Print actions without modifying the filesystem
  -h, --help            Show this help message

Examples:
  ./install.sh --target all --scope global
  ./install.sh --target all --scope global --with-okf-skill
  ./install.sh --target claude --scope project --project-dir /path/to/repo
  ./install.sh --target antigravity --mode copy
  ./install.sh --target all --uninstall
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --target)         TARGET="${2:-}"; shift 2 ;;
    --scope)          SCOPE="${2:-}"; shift 2 ;;
    --project-dir)    PROJECT_DIR="${2:-}"; shift 2 ;;
    --mode)           MODE="${2:-}"; shift 2 ;;
    --with-okf-skill) WITH_OKF_SKILL=1; shift ;;
    --uninstall)      UNINSTALL=1; shift ;;
    --print-rule)     cat "${SKILLS_SRC}/okf-flow/assets/templates/agents-rule.md.tpl"; exit 0 ;;
    --dry-run)        DRY_RUN=1; shift ;;
    -h|--help)        usage; exit 0 ;;
    *)                echo "Unknown option: $1" >&2; usage; exit 2 ;;
  esac
done

resolve_dirs() {
  local t="$1"
  local base
  if [[ "$SCOPE" == "global" ]]; then
    base="$HOME"
  elif [[ "$SCOPE" == "project" ]]; then
    base="$PROJECT_DIR"
  else
    echo "Invalid --scope: $SCOPE (expected global or project)" >&2
    exit 2
  fi

  case "$t" in
    agents|antigravity) echo "${base}/.agents/skills" ;;
    claude)             echo "${base}/.claude/skills" ;;
    codex)              echo "${base}/.agents/skills" "${base}/.codex/skills" ;;
    workbuddy)          echo "${base}/.workbuddy/skills" ;;
    codebuddy)          echo "${base}/.codebuddy/skills" ;;
    zcode)              echo "${base}/.agents/skills" "${base}/.zcode/skills" ;;
    all)
      echo "${base}/.agents/skills" \
           "${base}/.claude/skills" \
           "${base}/.codex/skills" \
           "${base}/.workbuddy/skills" \
           "${base}/.codebuddy/skills" \
           "${base}/.zcode/skills"
      ;;
    *)
      echo "Invalid --target: $t" >&2
      exit 2
      ;;
  esac
}

run_cmd() {
  if [[ "$DRY_RUN" -eq 1 ]]; then
    echo "[dry-run] $*"
  else
    "$@"
  fi
}

SKILL_NAMES=()
for dir in "${SKILLS_SRC}"/*/; do
  [[ -f "${dir}/SKILL.md" ]] && SKILL_NAMES+=("$(basename "$dir")")
done

if [[ ${#SKILL_NAMES[@]} -eq 0 ]]; then
  echo "No skills found under ${SKILLS_SRC}" >&2
  exit 1
fi

read -r -a TARGET_DIRS <<< "$(resolve_dirs "$TARGET")"

for dest_root in "${TARGET_DIRS[@]}"; do
  if [[ "$UNINSTALL" -eq 1 ]]; then
    echo "Removing okf-flow skills from ${dest_root} ..."
    for name in "${SKILL_NAMES[@]}"; do
      dest="${dest_root}/${name}"
      if [[ -L "$dest" || -d "$dest" ]]; then
        run_cmd rm -rf "$dest"
        echo "  - removed ${dest}"
      fi
    done
    continue
  fi

  echo "Installing okf-flow skills (${MODE}) -> ${dest_root}"
  run_cmd mkdir -p "$dest_root"
  for name in "${SKILL_NAMES[@]}"; do
    src="${SKILLS_SRC}/${name}"
    dest="${dest_root}/${name}"
    if [[ -L "$dest" || -d "$dest" ]]; then
      run_cmd rm -rf "$dest"
    fi
    if [[ "$MODE" == "symlink" ]]; then
      run_cmd ln -s "$src" "$dest"
    elif [[ "$MODE" == "copy" ]]; then
      run_cmd cp -R "$src" "$dest"
    else
      echo "Invalid --mode: $MODE (expected symlink or copy)" >&2
      exit 2
    fi
    echo "  + ${name} -> ${dest}"
  done
done

echo "Done. Installed slash commands: $(printf '/%s ' "${SKILL_NAMES[@]}")"

if [[ "$UNINSTALL" -eq 0 ]]; then
  OKF_SKILL_PRESENT=0
  for d in "${TARGET_DIRS[@]}"; do
    if [[ -d "${d}/okf" || -L "${d}/okf" ]]; then
      OKF_SKILL_PRESENT=1
      break
    fi
  done

  if [[ "$WITH_OKF_SKILL" -eq 1 && "$OKF_SKILL_PRESENT" -eq 0 ]]; then
    echo "Installing companion okf-skill for full OKF brain loop..."
    SIBLING_INSTALLER="${SCRIPT_DIR}/../okf-skill/install.sh"
    EXTRA_ARGS=(--target "$TARGET" --scope "$SCOPE" --mode "$MODE")
    [[ "$SCOPE" == "project" ]] && EXTRA_ARGS+=(--project-dir "$PROJECT_DIR")
    [[ "$DRY_RUN" -eq 1 ]] && EXTRA_ARGS+=(--dry-run)
    if [[ -x "$SIBLING_INSTALLER" ]]; then
      "$SIBLING_INSTALLER" "${EXTRA_ARGS[@]}"
    elif [[ "$DRY_RUN" -eq 1 ]]; then
      echo "[dry-run] git clone --depth 1 https://github.com/choococo/okf-skill.git <tmp> && <tmp>/install.sh ${EXTRA_ARGS[*]}"
    else
      TMP_OKF="$(mktemp -d)"
      trap 'rm -rf "$TMP_OKF"' EXIT
      git clone --depth 1 https://github.com/choococo/okf-skill.git "${TMP_OKF}/okf-skill"
      "${TMP_OKF}/okf-skill/install.sh" --target "$TARGET" --scope "$SCOPE" --mode copy $([[ "$SCOPE" == "project" ]] && echo "--project-dir $PROJECT_DIR")
    fi
  elif [[ "$OKF_SKILL_PRESENT" -eq 0 ]]; then
    echo "Tip: okf-skill is optional. Run with --with-okf-skill to also install /okf & /okf-update for the full OKF brain loop."
  fi
fi
