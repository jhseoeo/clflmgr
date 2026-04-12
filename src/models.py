from __future__ import annotations

import json
import re
import shlex
import time
from dataclasses import dataclass, field

# Tool name → JSON field to extract for pattern matching.
# If not listed, falls back to matching the full JSON string.
_MATCH_FIELDS: dict[str, str] = {
    "Bash": "command",
    "Write": "file_path",
    "Edit": "file_path",
    "Read": "file_path",
    "Glob": "pattern",
    "Grep": "pattern",
}

# Shell operators used to split commands into segments.
_SHELL_SEPARATORS = re.compile(r"\s*(?:&&|\|\||[;|])\s*")


def _split_shell_segments(command: str) -> list[str]:
    """Split a shell command into segments by &&, ||, ;, |.

    Respects quoted strings so that e.g. echo "a && b" stays as one segment.
    Falls back to regex split if shlex fails (unbalanced quotes, etc.).
    """
    try:
        tokens = shlex.split(command)
        # Reconstruct the command with quotes resolved, then split
        # This approach is imperfect, so we split the raw string instead
        # but use shlex to validate that quotes are balanced.
    except ValueError:
        pass
    # Split on unquoted shell operators using a state machine:
    # track whether we're inside single/double quotes.
    segments: list[str] = []
    current: list[str] = []
    in_single = False
    in_double = False
    i = 0
    while i < len(command):
        ch = command[i]
        if ch == "'" and not in_double:
            in_single = not in_single
            current.append(ch)
        elif ch == '"' and not in_single:
            in_double = not in_double
            current.append(ch)
        elif ch == "\\" and i + 1 < len(command) and not in_single:
            current.append(ch)
            current.append(command[i + 1])
            i += 1
        elif not in_single and not in_double:
            # Check for shell separators
            rest = command[i:]
            m = re.match(r"&&|\|\||[;|]", rest)
            if m:
                seg = "".join(current).strip()
                if seg:
                    segments.append(seg)
                current = []
                i += len(m.group()) - 1
            else:
                current.append(ch)
        else:
            current.append(ch)
        i += 1
    seg = "".join(current).strip()
    if seg:
        segments.append(seg)
    return segments if segments else [command]


@dataclass
class Rule:
    """Defines a gating rule for tool usage."""

    id: str
    matcher: str  # Tool name to match (e.g. "Bash", "Write", "Edit")
    pattern: str  # Regex pattern for tool input
    message: str  # Warning message displayed when blocked
    match_mode: str = "segment_start"  # "regex" or "segment_start"
    timeout: int = 30  # Flag expiry time in seconds

    def matches(self, tool_name: str, tool_input: str) -> bool:
        if self.matcher != tool_name:
            return False
        target = self._extract_match_target(tool_name, tool_input)
        if self.match_mode == "segment_start" and tool_name == "Bash":
            return self._match_segment_start(target)
        return bool(re.search(self.pattern, target))

    def _match_segment_start(self, command: str) -> bool:
        """Match pattern at the start of each shell command segment."""
        for segment in _split_shell_segments(command):
            if re.match(self.pattern, segment):
                return True
        return False

    @staticmethod
    def _extract_match_target(tool_name: str, tool_input: str) -> str:
        """Extract the relevant field from tool input for pattern matching."""
        field_name = _MATCH_FIELDS.get(tool_name)
        if not field_name:
            return tool_input
        try:
            data = json.loads(tool_input)
            return data.get(field_name, tool_input)
        except (json.JSONDecodeError, AttributeError):
            return tool_input

    def to_dict(self) -> dict:
        d = {
            "id": self.id,
            "matcher": self.matcher,
            "pattern": self.pattern,
            "message": self.message,
            "timeout": self.timeout,
        }
        if self.match_mode != "segment_start":
            d["match_mode"] = self.match_mode
        return d

    @classmethod
    def from_dict(cls, data: dict) -> Rule:
        return cls(
            id=data["id"],
            matcher=data["matcher"],
            pattern=data["pattern"],
            message=data["message"],
            match_mode=data.get("match_mode", "segment_start"),
            timeout=data.get("timeout", 30),
        )


@dataclass
class Flag:
    """Active flag - represents a retry-allowed state."""

    rule_id: str
    created_at: float = field(default_factory=time.time)

    def is_expired(self, timeout: int) -> bool:
        return (time.time() - self.created_at) >= timeout

    def remaining(self, timeout: int) -> float:
        return max(0.0, timeout - (time.time() - self.created_at))
