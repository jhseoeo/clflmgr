#!/usr/bin/env python3
"""SessionStart hook: Starts the clflmgr daemon as a background process."""

import json
import os
import subprocess
import sys
from pathlib import Path

PLUGIN_ROOT = os.environ.get(
    "CLAUDE_PLUGIN_ROOT",
    str(Path(__file__).resolve().parent.parent.parent),
)

sys.path.insert(0, PLUGIN_ROOT)

from src.paths import get_pid_path, get_socket_path


def is_daemon_running(project_dir: str) -> bool:
    pid_path = get_pid_path(project_dir)
    socket_path = get_socket_path(project_dir)

    if not pid_path.exists():
        return False
    try:
        pid = int(pid_path.read_text().strip())
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, ValueError):
        pid_path.unlink(missing_ok=True)
        socket_path.unlink(missing_ok=True)
        return False


def main() -> None:
    # Read hook input from stdin (extract cwd)
    raw = sys.stdin.read()
    hook_input = json.loads(raw) if raw.strip() else {}
    project_dir = hook_input.get("cwd", os.getcwd())

    if is_daemon_running(project_dir):
        return

    daemon_script = os.path.join(PLUGIN_ROOT, "src", "daemon.py")

    subprocess.Popen(
        [sys.executable, daemon_script],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        env={
            **os.environ,
            "CLAUDE_PLUGIN_ROOT": PLUGIN_ROOT,
            "CLFLMGR_PROJECT_DIR": project_dir,
        },
    )


if __name__ == "__main__":
    main()
