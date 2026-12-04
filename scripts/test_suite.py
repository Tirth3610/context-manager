#!/usr/bin/env python3
"""
Automated test suite for state_engine.py and hook_runner.py.
Verifies AST symbol validation, path validation, snapshot archiving, and hook JSON I/O.
"""

import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from state_engine import archive_snapshot, get_state_dir, init_state, verify_state  # noqa: E402


class TestContextManager(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=self.root, check=True)
        subprocess.run(["git", "config", "user.name", "Test User"], cwd=self.root, check=True)

        # Create sample Python and TypeScript source files
        (self.root / "src").mkdir()
        (self.root / "src" / "auth.py").write_text(
            "class TokenValidator:\n    pass\n\ndef verify_jwt(token: str) -> bool:\n    return True\n",
            encoding="utf-8",
        )
        (self.root / "src" / "webhook.ts").write_text(
            "export async function handleStripeWebhook(req: Request) {}\nconst helperFn = () => {};\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_valid_paths_and_ast_symbols_pass(self) -> None:
        state_file = init_state(self.root)
        state_file.write_text(
            "# Branch State: default\n\n"
            "## Current Objective\n- Build auth\n\n"
            "## Verified Files & Symbols\n"
            "- `src/auth.py::TokenValidator`\n"
            "- `src/auth.py::verify_jwt`\n"
            "- `src/webhook.ts::handleStripeWebhook`\n",
            encoding="utf-8",
        )
        errors = verify_state(state_file, self.root)
        self.assertEqual(errors, [])

    def test_hallucinated_path_and_symbol_fail(self) -> None:
        state_file = init_state(self.root)
        state_file.write_text(
            "# Branch State: default\n\n"
            "## Verified Files & Symbols\n"
            "- `src/non_existent.py`\n"
            "- `src/auth.py::non_existent_function`\n"
            "- `src/webhook.ts::fakeTsFunction`\n",
            encoding="utf-8",
        )
        errors = verify_state(state_file, self.root)
        self.assertEqual(len(errors), 3)
        self.assertTrue(any("Missing file path" in e for e in errors))
        self.assertTrue(any("Hallucinated Python symbol" in e for e in errors))
        self.assertTrue(any("Hallucinated JS/TS symbol" in e for e in errors))

    def test_archive_snapshot_creates_handoff(self) -> None:
        state_file = init_state(self.root)
        state_dir = get_state_dir(self.root, create=True)
        dest = archive_snapshot(state_dir)
        self.assertTrue(dest.exists())
        self.assertEqual(dest.read_text(encoding="utf-8"), state_file.read_text(encoding="utf-8"))

    def test_hook_runner_session_start_and_stop_blocking(self) -> None:
        hook_script = SCRIPT_DIR / "hook_runner.py"

        # 1. Modify a code file without creating STATE.md -> Stop hook MUST block
        (self.root / "src" / "new_feature.py").write_text("x = 1\n", encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(hook_script), "stop"],
            cwd=self.root,
            input="{}",
            text=True,
            capture_output=True,
            check=True,
        )
        decision = json.loads(proc.stdout)
        self.assertEqual(decision["decision"], "block")

        # 2. Write valid STATE.md -> Stop hook allows exit & SessionStart injects context
        state_file = init_state(self.root)
        state_file.write_text(
            "# Branch State: default\n\n"
            "## Verified Files & Symbols\n"
            "- `src/new_feature.py`\n",
            encoding="utf-8",
        )
        proc_ok = subprocess.run(
            [sys.executable, str(hook_script), "stop"],
            cwd=self.root,
            input="{}",
            text=True,
            capture_output=True,
            check=True,
        )
        self.assertEqual(proc_ok.stdout.strip(), "")

        proc_start = subprocess.run(
            [sys.executable, str(hook_script), "session_start"],
            cwd=self.root,
            input="{}",
            text=True,
            capture_output=True,
            check=True,
        )
        start_json = json.loads(proc_start.stdout)
        self.assertIn("Active Branch Working State", start_json["hookSpecificOutput"]["additionalContext"])


if __name__ == "__main__":
    unittest.main(verbosity=2)