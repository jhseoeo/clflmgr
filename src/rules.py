"""Reads and checks rule files.

Knows nothing about the daemon or its socket: the daemon loads rules through
this module, and the SessionStart hook uses it to tell the user what is wrong.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from src.models import Rule

MATCH_MODES = ("regex", "segment_start")


class RuleFileError(Exception):
    """The file as a whole cannot be used."""


@dataclass
class RuleFile:
    """What one rule file contains. An invalid rule does not affect the others."""

    rules: list[Rule] = field(default_factory=list)
    invalid: list = field(default_factory=list)  # entries left out, as written
    problems: list[str] = field(default_factory=list)  # one line per finding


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


def read_rule_file(path: Path) -> RuleFile:
    """Read one rule file. A missing file is an empty one.

    Raises RuleFileError if the file cannot be read as a list of rules.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, NotADirectoryError):
        return RuleFile()
    except OSError as e:
        raise RuleFileError(f"cannot read the file: {e.strerror}") from e
    except ValueError as e:
        raise RuleFileError(f"not valid JSON: {e}") from e
    if not isinstance(data, dict) or not isinstance(data.get("rules", []), list):
        raise RuleFileError('expected {"rules": [...]}')

    result = RuleFile()
    for number, entry in enumerate(data.get("rules", []), 1):
        has_id = isinstance(entry, dict) and "id" in entry
        name = f'rule "{entry["id"]}"' if has_id else f"rule #{number}"
        error = rule_error(entry)
        if error:
            result.invalid.append(entry)
            result.problems.append(f"{name} is not used: {error}")
            continue
        rule = Rule.from_dict(entry)
        result.rules.append(rule)
        if rule.match_mode not in MATCH_MODES:
            result.problems.append(
                f'{name}: unknown match_mode "{rule.match_mode}", using "regex"'
            )
    return result
