#!/usr/bin/env python3
"""PreToolUse hook: Sends a tool usage check to the daemon and gates accordingly.

Output JSON to stdout:
- (no output)              → allowed
- hookSpecificOutput.deny  → blocked, agent continues turn and can retry
"""

import asyncio
import json
import os
import sys
from pathlib import Path

PLUGIN_ROOT = os.environ.get(
    "CLAUDE_PLUGIN_ROOT",
    str(Path(__file__).resolve().parent.parent.parent),
)

sys.path.insert(0, PLUGIN_ROOT)

from src.paths import get_socket_path


async def check_gate(
    socket_path: Path,
    session_id: str,
    tool_name: str,
    tool_input: str,
    tool_use_id: str,
) -> tuple[bool, str]:
    """Send check request to daemon. Returns: (allowed, message)."""
    try:
        reader, writer = await asyncio.open_unix_connection(str(socket_path))
    except (ConnectionRefusedError, FileNotFoundError):
        # Fail-open: allow if daemon is unavailable
        return True, ""

    try:
        request = {
            "action": "check",
            "session_id": session_id,
            "tool_name": tool_name,
            "tool_input": tool_input,
            "tool_use_id": tool_use_id,
        }
        writer.write(json.dumps(request).encode() + b"\n")
        await writer.drain()

        data = await reader.readline()
        response = json.loads(data.decode())

        allowed = response.get("allowed", True)
        message = response.get("message", "")
        return allowed, message
    finally:
        writer.close()
        await writer.wait_closed()


def main() -> None:
    raw = sys.stdin.read()
    if not raw.strip():
        sys.exit(0)

    hook_input = json.loads(raw)
    session_id = hook_input.get("session_id", "")
    project_dir = hook_input.get("cwd", os.getcwd())
    tool_name = hook_input.get("tool_name", "")
    tool_input = json.dumps(hook_input.get("tool_input", {}))
    tool_use_id = hook_input.get("tool_use_id", "")

    socket_path = get_socket_path(project_dir)

    allowed, message = asyncio.run(
        check_gate(socket_path, session_id, tool_name, tool_input, tool_use_id)
    )

    if allowed:
        sys.exit(0)
    else:
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": message,
            }
        }))
        sys.exit(0)


if __name__ == "__main__":
    main()
