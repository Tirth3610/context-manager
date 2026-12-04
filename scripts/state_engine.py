#!/usr/bin/env python3
"""
Production State Engine for context-manager skill.
Zero external dependencies (Python 3.10+ stdlib only).

Capabilities:
- Git branch & worktree isolation (.context/branches/<branch_slug>/STATE.md)
- Deterministic file path verification on disk
- Python AST verification for `file.py::Symbol` references
- TypeScript / JavaScript symbol verification for `file.ts::symbol` references
- Atomic snapshot archiving to `handoffs/`
- Environment & cross-harness hook diagnostics (`doctor`)
"""

import ast
import json
import pathlib
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone

MAX_STATE_LINES = 120

FILE_PATH_PATTERN = re.compile(
    r"`([a-zA-Z0-9_./-]+\.(?:py|ts|tsx|js|jsx|mjs|cjs|go|rs|java|kt|rb|php|sh|sql|json|yaml|yml|toml|md|html|css|scss))`"
)
SYMBOL_PATTERN = re.compile(
    r"`([a-zA-Z0-9_./-]+\.(?:py|ts|tsx|js|jsx))::([a-zA-Z0-9_]+)`"
)


def get_repo_root() -> pathlib.Path:
    try:
        root = subprocess.check_output(
            ["git", "rev-parse", "--show-toplevel"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        if root:
            return pathlib.Path(root)
    except Exception:
        pass
    return pathlib.Path.cwd()


def get_branch_slug(repo_root: pathlib.Path) -> str:
    try:
        branch = subprocess.check_output(
            ["git", "-C", str(repo_root), "rev-parse", "--abbrev-ref", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        if branch and branch != "HEAD":
            return re.sub(r"[^a-zA-Z0-9_-]", "_", branch)
        short_sha = subprocess.check_output(
            ["git", "-C", str(repo_root), "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        if short_sha:
            return f"detached_{short_sha}"
    except Exception:
        pass
    return "default"


def get_state_dir(repo_root: pathlib.Path | None = None, create: bool = True) -> pathlib.Path:
    root = repo_root or get_repo_root()
    slug = get_branch_slug(root)
    state_dir = root / ".context" / "branches" / slug
    if create:
        state_dir.mkdir(parents=True, exist_ok=True)
        (state_dir / "handoffs").mkdir(exist_ok=True)
    return state_dir


def _verify_python_symbol(file_path: pathlib.Path, symbol: str) -> str | None:
    try:
        source = file_path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(file_path))
    except SyntaxError as exc:
        return f"SyntaxError while parsing `{file_path}` at line {exc.lineno}"
    except Exception as exc:
        return f"Could not read `{file_path}`: {exc}"

    defined: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            defined.add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    defined.add(target.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            defined.add(node.target.id)

    if symbol not in defined:
        return f"Hallucinated Python symbol `{symbol}` not found in `{file_path}`"
    return None


def _verify_ts_js_symbol(file_path: pathlib.Path, symbol: str) -> str | None:
    try:
        source = file_path.read_text(encoding="utf-8")
    except Exception as exc:
        return f"Could not read `{file_path}`: {exc}"

    escaped = re.escape(symbol)
    patterns = [
        rf"\bfunction\s+{escaped}\b",
        rf"\bclass\s+{escaped}\b",
        rf"\binterface\s+{escaped}\b",
        rf"\btype\s+{escaped}\b",
        rf"\benum\s+{escaped}\b",
        rf"\b(?:const|let|var)\s+{escaped}\b",
        rf"\bexport\s+\{{[^}}]*\b{escaped}\b[^}}]*\}}",
        rf"^\s*(?:public|private|protected|static|async|readonly|\s)*{escaped}\s*\(",
    ]
    if not any(re.search(pat, source, re.MULTILINE) for pat in patterns):
        return f"Hallucinated JS/TS symbol `{symbol}` not found in `{file_path}`"
    return None


def verify_state(state_path: pathlib.Path, repo_root: pathlib.Path | None = None) -> list[str]:
    root = repo_root or get_repo_root()
    if not state_path.exists():
        return [f"State file does not exist: {state_path}"]

    text = state_path.read_text(encoding="utf-8")
    errors: list[str] = []

    # 1. Check line budget
    lines = text.splitlines()
    if len(lines) > MAX_STATE_LINES:
        errors.append(
            f"STATE.md exceeds {MAX_STATE_LINES} lines ({len(lines)} lines). Compress it to prevent context bloat."
        )

    # 2. Verify all backticked file paths
    checked_paths: set[str] = set()
    for rel_path in FILE_PATH_PATTERN.findall(text):
        if rel_path in checked_paths:
            continue
        checked_paths.add(rel_path)
        target = (root / rel_path).resolve()
        if not target.exists():
            errors.append(f"Missing file path: `{rel_path}`")

    # 3. Verify `file::Symbol` citations via AST (Python) or structural regex (TS/JS)
    checked_symbols: set[tuple[str, str]] = set()
    for rel_path, symbol in SYMBOL_PATTERN.findall(text):
        if (rel_path, symbol) in checked_symbols:
            continue
        checked_symbols.add((rel_path, symbol))
        target = (root / rel_path).resolve()
        if not target.exists():
            errors.append(f"Missing file for symbol citation: `{rel_path}::{symbol}`")
            continue
        if target.suffix == ".py":
            err = _verify_python_symbol(target, symbol)
        else:
            err = _verify_ts_js_symbol(target, symbol)
        if err:
            errors.append(err)

    return errors


def archive_snapshot(state_dir: pathlib.Path) -> pathlib.Path:
    state_file = state_dir / "STATE.md"
    handoffs_dir = state_dir / "handoffs"
    handoffs_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest = handoffs_dir / f"{ts}_STATE.md"
    shutil.copy2(state_file, dest)

    # Retain the 25 most recent handoffs per branch to keep repo size bounded
    existing = sorted(handoffs_dir.glob("*_STATE.md"))
    for old_file in existing[:-25]:
        old_file.unlink(missing_ok=True)

    return dest


def init_state(repo_root: pathlib.Path) -> pathlib.Path:
    context_dir = repo_root / ".context"
    context_dir.mkdir(parents=True, exist_ok=True)

    decisions_file = context_dir / "DECISIONS.md"
    if not decisions_file.exists():
        decisions_file.write_text(
            "# Architectural Decisions Log\n\n"
            "Append permanent architectural decisions below. Never delete past entries.\n\n"
            "<!-- Example:\n"
            "## [2026-12-04] Use PostgreSQL Transactional Outbox\n"
            "- **Context:** Need reliable event publishing without dual-write races.\n"
            "- **Decision:** Write events to `outbox_events` in the same DB transaction.\n"
            "-->\n",
            encoding="utf-8",
        )

    state_dir = get_state_dir(repo_root, create=True)
    state_file = state_dir / "STATE.md"
    if not state_file.exists():
        branch = get_branch_slug(repo_root)
        state_file.write_text(
            f"# Branch State: {branch}\n\n"
            "## Current Objective\n"
            "- Define the active feature or bugfix goal here.\n\n"
            "## Verified Files & Symbols\n"
            "- None recorded yet (format: path/to/file.py or path/to/file.py::Symbol).\n\n"
            "## Active Plan & Next Steps\n"
            "1. Inspect relevant files and update this plan.\n\n"
            "## Dead Ends (Do Not Retry)\n"
            "- None recorded yet.\n",
            encoding="utf-8",
        )
    return state_file


def _check_antigravity_hooks(repo_root: pathlib.Path) -> dict[str, bool]:
    hooks_file = repo_root / ".agents" / "hooks.json"
    if not hooks_file.exists():
        return {"configured": False, "valid_top_level_schema": False}
    try:
        data = json.loads(hooks_file.read_text(encoding="utf-8"))
        valid_schema = (
            isinstance(data, dict)
            and isinstance(data.get("SessionStart"), list)
            and isinstance(data.get("Stop"), list)
        )
        return {"configured": True, "valid_top_level_schema": valid_schema}
    except Exception:
        return {"configured": True, "valid_top_level_schema": False}


def run_doctor(repo_root: pathlib.Path) -> int:
    ag_status = _check_antigravity_hooks(repo_root)
    report = {
        "python_version": sys.version.split()[0],
        "python_ok": sys.version_info >= (3, 10),
        "repo_root": str(repo_root),
        "git_detected": (repo_root / ".git").exists(),
        "branch_slug": get_branch_slug(repo_root),
        "state_path": str(get_state_dir(repo_root, create=False) / "STATE.md"),
        "hooks_configured": {
            "antigravity": ag_status,
            "claude_code": (repo_root / ".claude" / "settings.json").exists(),
            "cursor": (repo_root / ".cursor" / "hooks.json").exists(),
            "gemini_cli": (repo_root / ".gemini" / "settings.json").exists(),
        },
    }
    print(json.dumps(report, indent=2))
    return 0 if report["python_ok"] else 1


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    root = get_repo_root()
    state_dir = get_state_dir(root, create=(cmd in {"init", "archive"}))
    state_file = state_dir / "STATE.md"

    if cmd == "path":
        print(state_file)
        return 0

    if cmd == "init":
        created = init_state(root)
        print(f"INITIALIZED: {created}")
        return 0

    if cmd == "verify":
        errors = verify_state(state_file, root)
        if errors:
            print("STATE VERIFICATION FAILED:", file=sys.stderr)
            for err in errors:
                print(f"  - {err}", file=sys.stderr)
            return 1
        print(f"VERIFIED: {state_file}")
        return 0

    if cmd == "archive":
        errors = verify_state(state_file, root)
        if errors:
            print("CANNOT ARCHIVE INVALID STATE:", file=sys.stderr)
            for err in errors:
                print(f"  - {err}", file=sys.stderr)
            return 1
        dest = archive_snapshot(state_dir)
        print(f"ARCHIVED: {dest}")
        return 0

    if cmd == "status":
        handoffs = list((state_dir / "handoffs").glob("*_STATE.md")) if (state_dir / "handoffs").exists() else []
        line_count = len(state_file.read_text(encoding="utf-8").splitlines()) if state_file.exists() else 0
        print(
            json.dumps(
                {
                    "branch": get_branch_slug(root),
                    "state_file": str(state_file),
                    "exists": state_file.exists(),
                    "lines": line_count,
                    "max_lines": MAX_STATE_LINES,
                    "archived_handoffs": len(handoffs),
                },
                indent=2,
            )
        )
        return 0

    if cmd == "doctor":
        return run_doctor(root)

    print(f"Unknown subcommand: {cmd}. Use: path | init | verify | archive | status | doctor", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())