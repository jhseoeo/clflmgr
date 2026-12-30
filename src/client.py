"""clflmgr CLI: shows the rules and flags that the hooks see for this project."""

from __future__ import annotations

import json
import os
import sys
import time

PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, PLUGIN_ROOT)

from src.models import Rule
from src.paths import RULES_FILE
from src.rules import load_rules
from src.state import read_session, remaining, session_ids

USAGE = """Usage: client.py <command>
Run it from the directory where you started Claude Code.

  list-rules               rules in effect here
  list-flags [session_id]  rules whose next matching call will go through"""


def list_flags(rules: list[Rule], session_id: str | None) -> list[dict]:
    now = time.time()
    flags = []
    for sid in [session_id] if session_id else session_ids():
        shown = read_session(sid)["shown"]
        for rule in rules:
            left = remaining(rule, shown, now)
            if left > 0:
                flags.append(
                    {
                        "session_id": sid,
                        "rule_id": rule.id,
                        "created_at": shown[str(rule.id)],
                        "remaining": left,
                    }
                )
    return flags


def main() -> int:
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command not in ("list-rules", "list-flags", "reload"):
        print(USAGE, file=sys.stderr)
        return 1

    if not os.path.exists(RULES_FILE):
        print(f"No {RULES_FILE} in {os.getcwd()}", file=sys.stderr)
    rules, notice = load_rules(PLUGIN_ROOT, os.getcwd())
    if notice:
        print(notice, file=sys.stderr)

    if command == "list-rules":
        output = json.dumps([r.to_dict() for r in rules], indent=2, ensure_ascii=False)
    elif command == "list-flags":
        session_id = sys.argv[2] if len(sys.argv) > 2 else None
        output = json.dumps(list_flags(rules, session_id), indent=2, ensure_ascii=False)
    else:
        # Older instructions end with this command, so it still answers.
        print("reload is no longer needed: rules are read on every tool call.", file=sys.stderr)
        output = json.dumps({"ok": not notice, "count": len(rules)})
    print(output)
    return 1 if notice else 0


if __name__ == "__main__":
    sys.exit(main())
