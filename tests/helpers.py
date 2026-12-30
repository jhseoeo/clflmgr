"""Shared helpers: throwaway projects driven through the real hook commands."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from src.paths import get_pid_path, get_socket_dir, get_socket_path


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
        self.addCleanup(self.stop_daemon)
        self.calls = 0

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
        self.env["PATH"] = f"{bin_dir}{os.pathsep}{self.env['PATH']}"

    # ── Rules ──

    @property
    def rules_path(self) -> Path:
        return self.project / ".claude" / "clflmgr-rules.json"

    def write_rules(self, *rules: dict) -> None:
        self.rules_path.write_text(json.dumps({"rules": list(rules)}))

    # ── Hooks ──

    def run_hook(self, event: str, **fields) -> subprocess.CompletedProcess:
        config = json.loads((self.plugin_root / "hooks" / "hooks.json").read_text())
        command = config["hooks"][event][0]["hooks"][0]["command"]
        payload = {
            "session_id": "session-a",
            "cwd": str(self.project),  # a call may override it
            "hook_event_name": event,
            **fields,
        }
        return subprocess.run(
            ["/bin/sh", "-c", command],
            input=json.dumps(payload),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            cwd=str(self.tmp),
            env={
                **self.env,
                "CLAUDE_PLUGIN_ROOT": str(self.plugin_root),
                "CLAUDE_PROJECT_DIR": str(self.project),
            },
            timeout=20,
        )

    def start_session(self, wait: bool = True) -> subprocess.CompletedProcess:
        result = self.run_hook("SessionStart", source="startup")
        if wait:
            self.assertTrue(self.wait_for_daemon(), result.stderr)
        return result

    def attempt(
        self,
        command: str,
        session: str = "session-a",
        then: str | None = "PostToolUse",
        **fields,
    ) -> str | None:
        """Make one tool call. Returns the block message, or None if allowed.

        `then` is the event that follows an allowed call. Claude Code sends none
        when the user refuses the call at the permission prompt.
        """
        self.calls += 1
        fields.setdefault("tool_use_id", f"toolu_{self.calls}")
        fields.setdefault("tool_name", "Bash")
        fields.setdefault("tool_input", {"command": command})
        result = self.run_hook("PreToolUse", session_id=session, **fields)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        if not result.stdout:
            if then:
                after = self.run_hook(then, session_id=session, **fields)
                self.assertEqual(
                    (after.returncode, after.stdout, after.stderr), (0, "", "")
                )
            return None
        output = json.loads(result.stdout)["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "PreToolUse")
        self.assertEqual(output["permissionDecision"], "deny")
        return output["permissionDecisionReason"]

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

    # ── Daemon ──

    def wait_for_daemon(self, timeout: float = 10.0) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if get_pid_path(str(self.project)).exists():
                return True
            time.sleep(0.02)
        return False

    def stop_daemon(self) -> None:
        """Stop only the daemon this test started, and remove only its directory."""
        pid_path = get_pid_path(str(self.project))
        try:
            os.kill(int(pid_path.read_text()), signal.SIGTERM)
        except (FileNotFoundError, ValueError, ProcessLookupError):
            pass
        deadline = time.time() + 5
        while get_socket_path(str(self.project)).exists() and time.time() < deadline:
            time.sleep(0.02)
        shutil.rmtree(get_socket_dir(str(self.project)), ignore_errors=True)
