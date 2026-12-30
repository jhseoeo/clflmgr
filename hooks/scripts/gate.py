#!/usr/bin/env python3
"""PreToolUse hook: blocks the first matching attempt and lets the retry through.

Output JSON to stdout:
- (no output)              → allowed
- hookSpecificOutput.deny  → blocked, agent continues turn and can retry
- systemMessage            → something is wrong, shown to the user

Anything unexpected allows the call and says so.
"""

import json
import os
import sys

PLUGIN_ROOT = os.environ.get("CLAUDE_PLUGIN_ROOT") or os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)

sys.path.insert(0, PLUGIN_ROOT)


def gate(hook_input: dict) -> dict:
    from src import state
    from src.paths import hook_project_dir
    from src.rules import load_rules

    session_id = hook_input.get("session_id", "")
    rules, notice = load_rules(PLUGIN_ROOT, hook_project_dir(hook_input))

    messages = []
    try:
        if state.is_new_notice(session_id, notice):
            messages.append(notice)
    except OSError:
        pass  # Cannot tell whether it was shown, and it must not repeat every call

    blocked_with = None
    try:
        blocked_with = state.check(
            rules,
            session_id,
            hook_input.get("tool_name", ""),
            json.dumps(hook_input.get("tool_input", {})),
        )
    except OSError as e:
        # Blocking without being able to remember it would block the retry too.
        messages.append(f"[clflmgr] A matching rule was not shown to Claude: {e}")

    output: dict = {}
    if messages:
        output["systemMessage"] = "\n\n".join(messages)
    if blocked_with is not None:
        output["hookSpecificOutput"] = {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": blocked_with,
        }
    return output


def main() -> None:
    try:
        output = gate(json.loads(sys.stdin.read() or "{}"))
    except Exception as e:
        output = {
            "systemMessage": f"[clflmgr] Rules were not checked: {type(e).__name__}: {e}"
        }
    if output:
        print(json.dumps(output))


if __name__ == "__main__":
    main()
