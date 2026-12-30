"""What clflmgr remembers between hook calls: one small JSON file per session.

    {"shown": {"<rule id>": <time the message was shown>}, "notice": "..."}

A rule id in "shown" is a flag: the next matching call within the rule's timeout
goes through and removes it. Claude Code runs hooks for parallel tool calls at
the same time, so every change is made under a file lock.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import time
from contextlib import contextmanager

from src.models import Rule
from src.paths import state_dir

STALE_SECONDS = 7 * 24 * 60 * 60


def check(
    rules: list[Rule], session_id: str, tool_name: str, tool_input: str
) -> str | None:
    """Return the message to block with, or None to allow the call.

    All matching rules are evaluated together. If any of them has no active
    flag, those get one and their messages are returned. If all have one, the
    flags are used up. Raises OSError if the session file cannot be used.
    """
    matched = [r for r in rules if r.matches(tool_name, tool_input)]
    if not matched:
        return None
    with _locked(session_id) as state:
        # Read the clock only now. A call that waited for the lock would
        # otherwise compare against a time before the flag was set.
        now = time.time()
        shown = state["shown"]
        unflagged = [r for r in matched if remaining(r, shown, now) <= 0]
        for rule in unflagged:
            shown[str(rule.id)] = now
        if not unflagged:
            for rule in matched:
                shown.pop(str(rule.id), None)
    return "\n\n".join(r.message for r in unflagged) if unflagged else None


def remaining(rule: Rule, shown: dict[str, float], now: float) -> float:
    """Seconds left on the rule's flag, or 0 if it has none."""
    age = now - shown.get(str(rule.id), float("-inf"))
    return max(0.0, rule.timeout - age) if age >= 0 else 0.0


def is_new_notice(session_id: str, notice: str) -> bool:
    """Record the current notice. True if the session has not been shown it yet.

    An empty notice clears the record, so the same problem is reported again if
    it comes back. Raises OSError if the session file cannot be used.
    """
    if read_session(session_id)["notice"] == notice:
        return False  # the usual case, without taking the lock
    with _locked(session_id) as state:
        is_new = state["notice"] != notice
        state["notice"] = notice
    return is_new and bool(notice)


def read_session(session_id: str) -> dict:
    try:
        with open(_session_path(session_id), "rb") as f:
            return _parse(f.read())
    except OSError:
        return _parse(b"")


def session_ids() -> list[str]:
    try:
        names = os.listdir(state_dir())
    except OSError:
        return []
    return sorted(name[:-5] for name in names if name.endswith(".json"))


def prepare() -> None:
    """Remove files of old sessions. Raises OSError if the directory is unusable."""
    os.makedirs(state_dir(), mode=0o700, exist_ok=True)
    if not os.access(state_dir(), os.W_OK | os.X_OK):
        raise PermissionError(f"{state_dir()} is not writable")
    for session_id in session_ids():
        path = _session_path(session_id)
        try:
            if time.time() - os.stat(path).st_mtime > STALE_SECONDS:
                os.unlink(path)
        except OSError:
            pass


def _session_path(session_id: str) -> str:
    name = re.sub(r"[^\w-]", "_", session_id) or "unknown"
    return os.path.join(state_dir(), name + ".json")


def _parse(raw: bytes) -> dict:
    """Damaged content counts as empty, so the worst case is one extra block."""
    try:
        data = json.loads(raw or b"{}")
    except (ValueError, RecursionError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    shown, notice = data.get("shown"), data.get("notice")
    if not isinstance(shown, dict):
        shown = {}
    return {
        "shown": {k: v for k, v in shown.items() if isinstance(v, (int, float))},
        "notice": notice if isinstance(notice, str) else "",
    }


@contextmanager
def _locked(session_id: str):
    """Yield the session's state under an exclusive lock, then save it."""
    os.makedirs(state_dir(), mode=0o700, exist_ok=True)
    path = _session_path(session_id)
    while True:
        f = os.fdopen(os.open(path, os.O_RDWR | os.O_CREAT, 0o600), "r+b")
        try:
            # Released when the file is closed, also if this process is killed.
            fcntl.flock(f, fcntl.LOCK_EX)
            if os.fstat(f.fileno()).st_nlink == 0:
                continue  # prepare() removed the file while we waited
            state = _parse(f.read())
            yield state
            f.seek(0)
            f.truncate()
            f.write(json.dumps(state).encode())
            return
        finally:
            f.close()
