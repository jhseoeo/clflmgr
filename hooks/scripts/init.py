#!/usr/bin/env python3
"""SessionStart hook: Starts the clflmgr daemon as a background process.

If a rule file has problems, prints {"systemMessage": ...}, which Claude Code
shows to the user. Nothing here can block a session or a tool call.
"""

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
from src.rules import RuleFileError, read_rule_file

MAX_PROBLEMS_SHOWN = 10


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


def describe_rule_problems(project_dir: str, daemon_was_running: bool) -> str:
    """Return a message for the user, or "" if the rule files are fine."""
    client = os.path.join(PLUGIN_ROOT, "src", "client.py")
    reload_hint = f'Fix the file, then run: python3 "{client}" reload'
    sections = []
    for path in (
        Path(project_dir) / ".claude" / "clflmgr-rules.json",
        Path(PLUGIN_ROOT) / "config" / "rules.json",
    ):
        try:
            problems = read_rule_file(path).problems
            hint = f"Other rules are not affected. {reload_hint}"
        except RuleFileError as e:
            problems = [str(e)]
            if daemon_was_running:
                hint = f"Rules loaded earlier stay active. {reload_hint}"
            else:
                hint = (
                    "No clflmgr rules are active. "
                    "Fix the file, then start a new session."
                )
        if problems:
            shown = [f"- {p}" for p in problems[:MAX_PROBLEMS_SHOWN]]
            if len(problems) > MAX_PROBLEMS_SHOWN:
                shown.append(f"- and {len(problems) - MAX_PROBLEMS_SHOWN} more")
            sections.append("\n".join([f"[clflmgr] Problem in {path}", *shown, hint]))
    return "\n\n".join(sections)


def start_daemon(project_dir: str) -> None:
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


def main() -> None:
    # Read hook input from stdin (extract cwd)
    raw = sys.stdin.read()
    hook_input = json.loads(raw) if raw.strip() else {}
    project_dir = hook_input.get("cwd", os.getcwd())

    was_running = is_daemon_running(project_dir)
    if not was_running:
        start_daemon(project_dir)

    message = describe_rule_problems(project_dir, was_running)
    if message:
        print(json.dumps({"systemMessage": message}))


if __name__ == "__main__":
    main()
