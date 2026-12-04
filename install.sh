### File 8: `install.sh`
```bash
#!/usr/bin/env bash
set -euo pipefail

# Idempotent installer for context-manager skill & deterministic lifecycle hooks.
# Supports Claude Code (.claude), Cursor (.cursor), and Gemini CLI (.gemini).

SKILL_SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET_DIR="$(pwd)"
HARNESS="all"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --target)
      TARGET_DIR="$(cd "$2" && pwd)"
      shift 2
      ;;
    --claude)
      HARNESS="claude"
      shift
      ;;
    --cursor)
      HARNESS="cursor"
      shift
      ;;
    --gemini)
      HARNESS="gemini"
      shift
      ;;
    --all)
      HARNESS="all"
      shift
      ;;
    *)
      echo "Usage: bash install.sh [--target /path/to/project] [--all|--claude|--cursor|--gemini]"
      exit 1
      ;;
  esac
done

if ! command -v python3 >/dev/null 2>&1; then
  echo "ERROR: python3 (3.10+) is required." >&2
  exit 1
fi

copy_skill() {
  local dest="$1"
  mkdir -p "$dest"
  cp "$SKILL_SRC/SKILL.md" "$dest/SKILL.md"
  rm -rf "$dest/scripts" "$dest/references" "$dest/hooks"
  cp -r "$SKILL_SRC/scripts" "$dest/scripts"
  cp -r "$SKILL_SRC/references" "$dest/references"
  cp -r "$SKILL_SRC/hooks" "$dest/hooks"
  chmod +x "$dest/scripts/"*.py
}

merge_claude_hooks() {
  local settings_file="$TARGET_DIR/.claude/settings.json"
  local runner_rel=".claude/skills/context-manager/scripts/hook_runner.py"
  mkdir -p "$TARGET_DIR/.claude"

  python3 - "$settings_file" "$runner_rel" <<'PY'
import json, pathlib, sys

settings_path = pathlib.Path(sys.argv[1])
runner = sys.argv[2]

data = {}
if settings_path.exists():
    try:
        data = json.loads(settings_path.read_text(encoding="utf-8"))
    except Exception:
        data = {}

hooks = data.setdefault("hooks", {})
events = {
    "SessionStart": f"python3 {runner} session_start",
    "PreCompact": f"python3 {runner} pre_compact",
    "Stop": f"python3 {runner} stop",
}

for event, cmd in events.items():
    groups = hooks.setdefault(event, [])
    already_present = any(
        h.get("command") == cmd
        for grp in groups
        for h in grp.get("hooks", [])
    )
    if not already_present:
        groups.append({"hooks": [{"type": "command", "command": cmd}]})

settings_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
PY
}

merge_cursor_hooks() {
  local hooks_file="$TARGET_DIR/.cursor/hooks.json"
  local runner_rel=".cursor/skills/context-manager/scripts/hook_runner.py"
  mkdir -p "$TARGET_DIR/.cursor"

  python3 - "$hooks_file" "$runner_rel" <<'PY'
import json, pathlib, sys

hooks_path = pathlib.Path(sys.argv[1])
runner = sys.argv[2]

data = {"version": 1, "hooks": {}}
if hooks_path.exists():
    try:
        data = json.loads(hooks_path.read_text(encoding="utf-8"))
    except Exception:
        data = {"version": 1, "hooks": {}}

data.setdefault("version", 1)
hooks = data.setdefault("hooks", {})
events = {
    "sessionStart": f"python3 {runner} session_start",
    "preCompact": f"python3 {runner} pre_compact",
    "stop": f"python3 {runner} stop",
}

for event, cmd in events.items():
    entries = hooks.setdefault(event, [])
    if not any(e.get("command") == cmd for e in entries):
        entries.append({"command": cmd})

hooks_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
PY
}

merge_gemini_hooks() {
  local settings_file="$TARGET_DIR/.gemini/settings.json"
  local runner_rel=".gemini/skills/context-manager/scripts/hook_runner.py"
  mkdir -p "$TARGET_DIR/.gemini"

  python3 - "$settings_file" "$runner_rel" <<'PY'
import json, pathlib, sys

settings_path = pathlib.Path(sys.argv[1])
runner = sys.argv[2]

data = {}
if settings_path.exists():
    try:
        data = json.loads(settings_path.read_text(encoding="utf-8"))
    except Exception:
        data = {}

hooks = data.setdefault("hooks", {})
events = {
    "SessionStart": f"python3 {runner} session_start",
    "PreCompress": f"python3 {runner} pre_compact",
    "AfterAgent": f"python3 {runner} stop",
}

for event, cmd in events.items():
    groups = hooks.setdefault(event, [])
    already_present = any(
        h.get("command") == cmd
        for grp in groups
        for h in grp.get("hooks", [])
    )
    if not already_present:
        groups.append({"hooks": [{"type": "command", "command": cmd}]})

settings_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
PY
}

# Install for selected harnesses
if [[ "$HARNESS" == "all" || "$HARNESS" == "claude" ]]; then
  copy_skill "$TARGET_DIR/.claude/skills/context-manager"
  merge_claude_hooks
  echo "[OK] Installed skill + hooks for Claude Code (.claude/)"
fi

if [[ "$HARNESS" == "all" || "$HARNESS" == "cursor" ]]; then
  copy_skill "$TARGET_DIR/.cursor/skills/context-manager"
  merge_cursor_hooks
  echo "[OK] Installed skill + hooks for Cursor (.cursor/)"
fi

if [[ "$HARNESS" == "all" || "$HARNESS" == "gemini" ]]; then
  copy_skill "$TARGET_DIR/.gemini/skills/context-manager"
  merge_gemini_hooks
  echo "[OK] Installed skill + hooks for Gemini CLI (.gemini/)"
fi

# Initialize .context/ directory & update .gitignore for transient recovery files
python3 "$SKILL_SRC/scripts/state_engine.py" init >/dev/null
GITIGNORE="$TARGET_DIR/.gitignore"
IGNORE_RULE=".context/branches/*/COMPACT_RECOVERY.txt"
if [[ -f "$GITIGNORE" ]]; then
  grep -qxF "$IGNORE_RULE" "$GITIGNORE" || echo "$IGNORE_RULE" >> "$GITIGNORE"
else
  echo "$IGNORE_RULE" > "$GITIGNORE"
fi

echo "[DONE] context-manager is active in $TARGET_DIR"