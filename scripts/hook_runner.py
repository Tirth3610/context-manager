    #!/usr/bin/env python3
"""
Deterministic Cross-Harness Lifecycle Hook Runner.
Supports Claude Code, Cursor, and Gemini CLI JSON stdin/stdout protocols.

Events handled:
- session_start : Injects .context/DECISIONS.md, active branch STATE.md, and compaction recovery notes.
- pre_compact   : Snapshots STATE.md and writes git status/diff summary before context compression.
- stop          : Blocks agent exit if code files changed without a valid, AST-verified STATE.md.
"""

import json
import pathlib
import subprocess
import sys

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from state_engine import (  # noqa: E402
    archive_snapshot,
    get_branch_slug,
    get_repo_root,
    get_state_dir,
    verify_state,
)


def _read_stdin_json() -> dict:
    try:
        raw = sys.stdin.read().strip()
        return json.loads(raw) if raw else {}
    except Exception:
        return {}


def handle_session_start(repo_root: pathlib.Path) -> None:
    state_dir = get_state_dir(repo_root, create=False)
    state_file = state_dir / "STATE.md"
    decisions_file = repo_root / ".context" / "DECISIONS.md"
    recovery_file = state_dir / "COMPACT_RECOVERY.txt"
    branch = get_branch_slug(repo_root)

    sections = [
        f"[context-manager active | branch: `{branch}` | state_file: `{state_file.relative_to(repo_root) if state_file.is_relative_to(repo_root) else state_file}`]"
    ]

    if decisions_file.exists():
        decisions_text = decisions_file.read_text(encoding="utf-8").strip()
        if decisions_text:
            sections.append("## Architectural Decisions (.context/DECISIONS.md)\n" + decisions_text[:2500])

    if state_file.exists():
        sections.append("## Active Branch Working State\n" + state_file.read_text(encoding="utf-8").strip())
    else:
        sections.append(
            "No STATE.md exists for this branch yet. Before making multi-file edits, initialize and maintain STATE.md."
        )

    if recovery_file.exists():
        sections.append(
            "## Post-Compaction Recovery Notice\n"
            + recovery_file.read_text(encoding="utf-8").strip()
        )
        # Clear one-time recovery banner after injecting it
        recovery_file.unlink(missing_ok=True)

    injected = "\n\n".join(sections)

    # Output format compatible with Claude Code (hookSpecificOutput.additionalContext)
    # and Cursor / Gemini CLI system context injection.
    output = {
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": injected,
        }
    }
    print(json.dumps(output))


def handle_pre_compact(repo_root: pathlib.Path) -> None:
    state_dir = get_state_dir(repo_root, create=True)
    state_file = state_dir / "STATE.md"

    archived_msg = "No STATE.md present to archive."
    if state_file.exists():
        dest = archive_snapshot(state_dir)
        archived_msg = f"Archived snapshot to {dest.name}."

    git_status = subprocess.getoutput(f"git -C '{repo_root}' status --short")
    git_diff_stat = subprocess.getoutput(f"git -C '{repo_root}' diff --stat")

    recovery_file = state_dir / "COMPACT_RECOVERY.txt"
    recovery_file.write_text(
        f"Context compaction occurred. {archived_msg}\n\n"
        f"Uncommitted files at compaction:\n{git_status or '(clean)'}\n\n"
        f"Diff summary:\n{git_diff_stat or '(none)'}\n",
        encoding="utf-8",
    )

    print(
        json.dumps(
            {
                "systemMessage": f"[context-manager] Pre-compaction snapshot saved in {state_dir}."
            }
        )
    )


def handle_stop(repo_root: pathlib.Path, payload: dict) -> None:
    # Guard against infinite stop-hook retry loops
    if payload.get("stop_hook_active") is True:
        sys.exit(0)

    state_dir = get_state_dir(repo_root, create=False)
    state_file = state_dir / "STATE.md"

    # Check if any non-.context files were modified or untracked
    dirty_code = subprocess.getoutput(
        f"git -C '{repo_root}' status --porcelain -- ':!.context'"
    ).strip()

    if dirty_code and not state_file.exists():
        rel_state = state_file.relative_to(repo_root) if state_file.is_relative_to(repo_root) else state_file
        print(
            json.dumps(
                {
                    "decision": "block",
                    "reason": (
                        f"[context-manager] Code files were modified, but `{rel_state}` does not exist. "
                        "Create and verify STATE.md with your current progress, verified file paths, and next steps before finishing."
                    ),
                }
            )
        )
        sys.exit(0)

    if state_file.exists():
        errors = verify_state(state_file, repo_root)
        if errors:
            formatted = "\n".join(f"- {e}" for e in errors)
            print(
                json.dumps(
                    {
                        "decision": "block",
                        "reason": (
                            "[context-manager] STATE.md failed anti-hallucination verification:\n"
                            f"{formatted}\n"
                            "Fix these paths/symbols in STATE.md before completing your turn."
                        ),
                    }
                )
            )
            sys.exit(0)

    sys.exit(0)


def main() -> int:
    event = sys.argv[1] if len(sys.argv) > 1 else ""
    payload = _read_stdin_json()
    repo_root = get_repo_root()

    if event == "session_start":
        handle_session_start(repo_root)
        return 0
    if event == "pre_compact":
        handle_pre_compact(repo_root)
        return 0
    if event == "stop":
        handle_stop(repo_root, payload)
        return 0

    print(f"Unknown hook event: {event}. Expected: session_start | pre_compact | stop", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())