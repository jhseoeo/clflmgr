"""Shared helpers: throwaway projects driven through the real hook commands."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))


def rule(id: str, pattern: str, **extra) -> dict:
    return {
        "id": id,
        "matcher": "Bash",
        "pattern": pattern,
        "message": f"note for {id}",
        **extra,
    }


class HookTestCase(unittest.TestCase):
    """Runs the commands from hooks.json the way Claude Code does: through sh."""

    plugin_root = REPO_ROOT

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="clflmgr test ")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.project = self.tmp / "project"
        (self.project / ".claude").mkdir(parents=True)

        # hooks.json calls "python3". Point it at the interpreter under test.
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        shim = bin_dir / "python3"
        shim.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
        shim.chmod(0o755)
        self.env = {
            k: v
            for k, v in os.environ.items()
            if k != "PYTHONPATH" and not k.startswith(("CLAUDE", "CLFLMGR"))
        }
        # State goes to ~/.cache, so give each test its own home.
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.env["HOME"] = str(self.home)
        self.env["PATH"] = f"{bin_dir}{os.pathsep}{self.env['PATH']}"

    # ── Rules ──

    @property
    def rules_path(self) -> Path:
        return self.project / ".claude" / "clflmgr-rules.json"

    def write_rules(self, *rules: dict) -> None:
        self.rules_path.write_text(json.dumps({"rules": list(rules)}))

    # ── State ──

    @property
    def state_dir(self) -> Path:
        return self.home / ".cache" / "clflmgr"

    def state_file(self, session: str = "session-a") -> Path:
        return self.state_dir / f"{session}.json"

    # ── Hooks ──

    def start_hook(self, event: str, **fields) -> subprocess.Popen:
        config = json.loads((self.plugin_root / "hooks" / "hooks.json").read_text())
        command = config["hooks"][event][0]["hooks"][0]["command"]
        payload = {
            "session_id": "session-a",
            "cwd": str(self.project),
            "hook_event_name": event,
            **fields,
        }
        process = subprocess.Popen(
            ["/bin/sh", "-c", command],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            cwd=str(self.tmp),
            env={
                "CLAUDE_PROJECT_DIR": str(self.project),
                **self.env,
                "CLAUDE_PLUGIN_ROOT": str(self.plugin_root),
            },
        )
        process.stdin.write(json.dumps(payload))
        process.stdin.close()
        process.stdin = None  # so that communicate() does not touch it again
        return process

    def finish_hook(self, process: subprocess.Popen) -> dict:
        """Return the hook's JSON output, or {} if it printed nothing."""
        stdout, stderr = process.communicate(timeout=20)
        self.assertEqual((process.returncode, stderr), (0, ""))
        return json.loads(stdout) if stdout else {}

    def start_session(self, **fields) -> str:
        """Run the SessionStart hook. Returns the message to the user, or ""."""
        output = self.finish_hook(self.start_hook("SessionStart", **fields))
        return output.get("systemMessage", "")

    def call(self, command: str = "", session: str = "session-a", **fields) -> dict:
        """Run the PreToolUse hook and return its output."""
        fields.setdefault("tool_name", "Bash")
        fields.setdefault("tool_input", {"command": command})
        return self.finish_hook(
            self.start_hook("PreToolUse", session_id=session, **fields)
        )

    def attempt(self, *args, **fields) -> str | None:
        """Make one tool call. Returns the block message, or None if allowed."""
        output = self.call(*args, **fields)
        self.assertNotIn("systemMessage", output)
        return self.block_message(output)

    def block_message(self, output: dict) -> str | None:
        if "hookSpecificOutput" not in output:
            return None
        decision = output["hookSpecificOutput"]
        self.assertEqual(decision["hookEventName"], "PreToolUse")
        self.assertEqual(decision["permissionDecision"], "deny")
        return decision["permissionDecisionReason"]

    # ── CLI ──

    def cli(
        self, *args: str, cwd: Path | None = None, **env: str
    ) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(self.plugin_root / "src" / "client.py"), *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            cwd=str(cwd or self.project),
            env={**self.env, **env},
            timeout=20,
        )
