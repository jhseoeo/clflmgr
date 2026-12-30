"""Reads and checks rule files. Called for every tool call, so edits apply at once."""

from __future__ import annotations

import json
import os
import re

from src.models import Rule
from src.paths import RULES_FILE

MATCH_MODES = ("regex", "segment_start")
MAX_PROBLEMS_SHOWN = 10


class RuleFileError(Exception):
    """The file as a whole cannot be used."""


def load_rules(plugin_root: str, project_dir: str) -> tuple[list[Rule], str]:
    """Return the active rules, and a notice for the user or "" if all is well.

    Project rules override plugin rules when IDs match. A problem in one file,
    or in one rule, does not affect the others.
    """
    merged: dict = {}
    notices = []
    for path in (
        os.path.join(plugin_root, "config", "rules.json"),
        os.path.join(project_dir, RULES_FILE),
    ):
        try:
            rules, problems = read_rule_file(path)
            effect = "Other rules still work."
        except RuleFileError as e:
            rules, problems = [], [str(e)]
            effect = "Its rules are off until it is fixed."
        for rule in rules:
            merged[rule.id] = rule
        if problems:
            lines = [f"- {p}" for p in problems[:MAX_PROBLEMS_SHOWN]]
            if len(problems) > MAX_PROBLEMS_SHOWN:
                lines.append(f"- and {len(problems) - MAX_PROBLEMS_SHOWN} more")
            notices.append("\n".join([f"[clflmgr] Problem in {path}", *lines, effect]))
    return list(merged.values()), "\n\n".join(notices)


def read_rule_file(path: str) -> tuple[list[Rule], list[str]]:
    """Return the usable rules and one line per problem. No file means no rules.

    Raises RuleFileError if the file cannot be read as a list of rules.
    """
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, NotADirectoryError):
        return [], []
    except OSError as e:
        raise RuleFileError(f"cannot read the file: {e.strerror}") from e
    except ValueError as e:
        raise RuleFileError(f"not valid JSON: {e}") from e
    if not isinstance(data, dict) or not isinstance(data.get("rules", []), list):
        raise RuleFileError('expected {"rules": [...]}')

    rules, problems = [], []
    for number, entry in enumerate(data.get("rules", []), 1):
        has_id = isinstance(entry, dict) and "id" in entry
        name = f'rule "{entry["id"]}"' if has_id else f"rule #{number}"
        error = rule_error(entry)
        if error:
            problems.append(f"{name} is not used: {error}")
            continue
        rule = Rule.from_dict(entry)
        rules.append(rule)
        if rule.match_mode not in MATCH_MODES:
            problems.append(
                f'{name}: unknown match_mode "{rule.match_mode}", using "regex"'
            )
    return rules, problems


def rule_error(entry: object) -> str | None:
    """Say why an entry cannot be used as a rule, or return None if it can."""
    if not isinstance(entry, dict):
        return "a rule must be a JSON object"
    missing = [k for k in ("id", "matcher", "pattern", "message") if k not in entry]
    if missing:
        return f"missing {', '.join(missing)}"
    if isinstance(entry["id"], (list, dict)):
        return "id must be a string"
    for key in ("matcher", "pattern", "message"):
        if not isinstance(entry[key], str):
            return f"{key} must be a string"
    if not isinstance(entry.get("timeout", 30), (int, float)):
        return "timeout must be a number of seconds"
    try:
        re.compile(entry["pattern"])
    except (re.error, OverflowError, RecursionError) as e:
        return f"invalid pattern: {e}"
    return None
