#!/usr/bin/env python3
"""PostToolUse / PostToolUseFailure hook: tells the daemon that a call ran.

A retry that got past gate.py may still be refused at the permission prompt, and
Claude Code fires neither event then. Clearing the flag here instead of in
gate.py keeps the retry open in that case.

Runs after every tool call, so it imports little and never prints anything.
"""

import json
import os
import socket
import sys
from pathlib import Path

PLUGIN_ROOT = os.environ.get(
    "CLAUDE_PLUGIN_ROOT",
    str(Path(__file__).resolve().parent.parent.parent),
)

sys.path.insert(0, PLUGIN_ROOT)

from src.paths import get_socket_path


def notify(socket_path: Path, session_id: str, tool_use_id: str) -> None:
    request = {"action": "done", "session_id": session_id, "tool_use_id": tool_use_id}
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(2)
        try:
            sock.connect(str(socket_path))
            sock.sendall(json.dumps(request).encode() + b"\n")
            # Wait for the reply, so the flag is gone before the next tool call.
            sock.recv(1024)
        except OSError:
            pass  # No daemon, nothing to clear


def main() -> None:
    raw = sys.stdin.read()
    if not raw.strip():
        return
    hook_input = json.loads(raw)
    session_id = hook_input.get("session_id", "")
    tool_use_id = hook_input.get("tool_use_id", "")
    if not tool_use_id:
        return

    # "cwd" is already the new directory if the command itself ran cd, so also
    # try the directory the session started in.
    project_dirs = {hook_input.get("cwd", os.getcwd())}
    started_in = os.environ.get("CLAUDE_PROJECT_DIR")
    if started_in:
        project_dirs.update((started_in, os.path.realpath(started_in)))
    for project_dir in project_dirs:
        notify(get_socket_path(project_dir), session_id, tool_use_id)


if __name__ == "__main__":
    main()
