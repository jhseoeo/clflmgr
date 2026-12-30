#!/usr/bin/env python3
"""SessionStart hook: housekeeping, and a message to the user if something is wrong.

Rules work without it. It reports problems before the first tool call and removes
state of old sessions.
"""

import json
import os
import sys

PLUGIN_ROOT = os.environ.get("CLAUDE_PLUGIN_ROOT") or os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)

sys.path.insert(0, PLUGIN_ROOT)

from src import state
from src.paths import hook_project_dir
from src.rules import load_rules


def main() -> None:
    hook_input = json.loads(sys.stdin.read() or "{}")
    rules, notice = load_rules(PLUGIN_ROOT, hook_project_dir(hook_input))
    messages = [notice] if notice else []
    try:
        if rules or notice:
            state.prepare()
            # Shown here in any case. Recorded so that gate.py does not repeat it.
            state.is_new_notice(hook_input.get("session_id", ""), notice)
    except OSError as e:
        messages.append(f"[clflmgr] Rules will not be shown to Claude: {e}")
    if messages:
        print(json.dumps({"systemMessage": "\n\n".join(messages)}))


if __name__ == "__main__":
    main()
