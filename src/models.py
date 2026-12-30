from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field

from src.shell import split_segments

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


@dataclass
class Rule:
    """Defines a gating rule for tool usage."""

    id: str
    matcher: str  # Tool name to match (e.g. "Bash", "Write", "Edit")
    pattern: str  # Regex pattern for tool input
    message: str  # Warning message displayed when blocked
    match_mode: str = "regex"  # "regex" or "segment_start"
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
        for segment in split_segments(command):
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
        if self.match_mode != "regex":
            d["match_mode"] = self.match_mode
        return d

    @classmethod
    def from_dict(cls, data: dict) -> Rule:
        return cls(
            id=data["id"],
            matcher=data["matcher"],
            pattern=data["pattern"],
            message=data["message"],
            match_mode=data.get("match_mode", "regex"),
            timeout=data.get("timeout", 30),
        )


@dataclass
class Flag:
    """Active flag - represents a retry-allowed state."""

    rule_id: str
    created_at: float = field(default_factory=time.time)
    # Tool calls this flag let through that have not reported back as run
    passed: set[str] = field(default_factory=set)

    def is_expired(self, timeout: int) -> bool:
        return (time.time() - self.created_at) >= timeout

    def remaining(self, timeout: int) -> float:
        return max(0.0, timeout - (time.time() - self.created_at))
