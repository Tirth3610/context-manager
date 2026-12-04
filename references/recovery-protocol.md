### File 7: `references/recovery-protocol.md`
```markdown
# Recovery Protocol: Context Drift, Compaction & Hallucination Reset

Execute this protocol whenever:
- A `Post-Compaction Recovery Notice` appears at session start.
- The agent has looped 3+ times on the same error without progress.
- You suspect context poisoning from earlier failed tool outputs.

## Step 1: Ground Truth Check (Out-of-Process)
Run these commands to establish ground truth from Git and disk rather than chat memory:
```bash
git status --short
git diff --stat
python3 <skill_dir>/scripts/state_engine.py verify