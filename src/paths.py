"""Where the project's rules and the per-session state live."""

from __future__ import annotations

import os

RULES_FILE = os.path.join(".claude", "clflmgr-rules.json")


def hook_project_dir(hook_input: dict) -> str:
    """The directory the session started in.

    The "cwd" in the hook input moves when Claude runs cd, so it is only used if
    Claude Code did not set CLAUDE_PROJECT_DIR.
    """
    return os.environ.get("CLAUDE_PROJECT_DIR") or hook_input.get("cwd") or os.getcwd()


def state_dir() -> str:
    return os.path.join(os.path.expanduser("~"), ".cache", "clflmgr")
