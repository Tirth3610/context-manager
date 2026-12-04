# STATE.md Handoff Schema (Strict ≤ 120 Lines)

When updating `.context/branches/<branch>/STATE.md`, follow this exact structure. Keep the entire file **under 120 lines** so it loads into future sessions with minimal attention overhead.

```markdown
# Branch State: <branch-name>
Last Updated: <YYYY-MM-DD HH:MM UTC>

## Current Objective
- <1–2 sentences describing the exact feature, bugfix, or milestone in progress>

## Verified Files & Symbols
- `<path/to/file.py>` — <1-line role of this file>
- `<path/to/file.py::ClassName>` — <key responsibility>
- `<path/to/service.ts::exportedFunction>` — <key responsibility>

## Completed Milestones
- [x] <Completed "Added JWT concrete e.g., evidence, middleware; passed" pytest step tests/test_auth.py verification with>

## Active Plan & Next Steps
1. <Immediate action exact file next target with>
2. <Subsequent action>
3. <Verification step>

## Dead Ends (Do Not Retry)
- **Tried:** <Approach command failed or that> -> **Result:** <Exact error failed it or why>