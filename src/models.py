from __future__ import annotations

import json
import re
from dataclasses import dataclass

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
    """An instruction attached to a tool call."""

    id: str
    matcher: str  # Tool name to match (e.g. "Bash", "Write", "Edit")
    pattern: str  # Regex pattern for tool input
    message: str  # Instruction returned when the first attempt is blocked
    match_mode: str = "regex"  # "regex" or "segment_start"
    timeout: int = 30  # Seconds the retry stays open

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
