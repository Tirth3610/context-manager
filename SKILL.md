---
name: context-manager
description: Production context and state management for multi-step software engineering tasks. Use when starting a feature, resuming a project, debugging across multiple files, recovering from context drift, or handing off work before clearing or compacting context.
license: MIT
compatibility: Requires Python 3.10+ and git. Designed for Claude Code, Cursor, Gemini CLI, and Codex CLI.
metadata:
  author: Tirth3610
  version: "1.0.0"
---

# Context & State Engineering Protocol

Treat the LLM context window as a **volatile cache** and `.context/` on disk as the **single source of truth**. Never rely on conversation history alone to remember architectural constraints, file paths, or failed approaches.

## 1. Three-Tier Memory Hierarchy
1. **Hot Working State (`.context/branches/<branch>/STATE.md`)**:
   - Mutable, branch-isolated working memory. **Strict limit: under 120 lines.**
   - Overwrite cleanly at every milestone using the exact schema in `references/handoff-schema.md`.
   - Find the active branch path dynamically via: `python3 <skill_dir>/scripts/state_engine.py path`
2. **Warm Architectural Decisions (`.context/DECISIONS.md`)**:
   - Append-only log of permanent project decisions (database schema rules, auth contracts, library choices, API invariants). Never delete past entries; append a `SUPERSEDED BY` note if a decision changes.
3. **Cold Session Snapshots (`.context/branches/<branch>/handoffs/`)**:
   - Immutable UTC-timestamped backups created automatically before every reset or context compaction.

## 2. Anti-Hallucination & Subagent Isolation Rules
- **Verify Before Citing**: Never write a file path, function signature, or class name into `STATE.md` unless you verified it via a tool call in this session.
- **Strict Citation Syntax**:
  - Backtick all file paths: `` `src/api/server.py` ``
  - Format Python symbols as `` `path/to/file.py::SymbolName` `` (verified via Python `ast`).
  - Format TypeScript/JavaScript symbols as `` `path/to/file.ts::symbolName` `` (verified via regex/export inspection).
- **Subagent Context Offloading**: Never dump multi-hundred-line test logs, stack traces, or broad codebase searches (>3 files) into the main conversation thread. Spawn an isolated subagent to inspect raw outputs and return **only** a distilled ≤5-bullet summary with exact `file::Symbol` citations.
- **Record Dead Ends**: Every failed debugging hypothesis or incompatible library behavior must be logged in the `Dead Ends (Do Not Retry)` section of `STATE.md` so future turns and sessions never repeat the mistake.

## 3. Mandatory Milestone & Pre-Exit Workflow
Before ending any turn where code files were modified, or before running `/clear`:
1. Update the active branch's `STATE.md` following `references/handoff-schema.md`.
2. Run verification and snapshot archiving:
   ```bash
   python3 <skill_dir>/scripts/state_engine.py archive