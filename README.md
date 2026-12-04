# context-manager

Production-grade context and state management skill for AI coding agents (**Claude Code**, **Cursor**, **Gemini CLI**, and **Codex CLI**).

Eliminates **context rot**, **context poisoning**, **goal drift**, and **hallucinated file paths/symbols** across long-running engineering projects using:
1. **Git-Branch Isolated State (`.context/branches/<branch>/STATE.md`)**: Parallel worktrees and feature branches never overwrite each other's memory.
2. **Zero-Dependency AST & Regex Verification (`state_engine.py`)**: Parses every backticked file path and `file::Symbol` citation against real files on disk before saving state—blocking hallucinated paths from entering future sessions.
3. **Deterministic Lifecycle Hooks (`hook_runner.py`)**: Automatically injects active state on `SessionStart`, archives emergency snapshots on `PreCompact`, and blocks `Stop` if code changed without verified state updates.

---

## Prerequisites
- **Python 3.10+** (standard library only — zero `pip` packages needed)
- **Git** (recommended for branch-scoped state isolation)

---

## Installation

### Option 1: One-Command CLI Install (`npx skills`)
```bash
npx skills add Tirth3610/context-manager
bash .agents/skills/context-manager/install.sh