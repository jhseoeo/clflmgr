from __future__ import annotations

import re
import time
from dataclasses import dataclass, field


@dataclass
class Rule:
    """Defines a gating rule for tool usage."""

    id: str
    matcher: str  # Tool name to match (e.g. "Bash", "Write", "Edit")
    pattern: str  # Regex pattern for tool input
    message: str  # Warning message displayed when blocked
    timeout: int = 30  # Flag expiry time in seconds

    def matches(self, tool_name: str, tool_input: str) -> bool:
        if self.matcher != tool_name:
            return False
        return bool(re.search(self.pattern, tool_input))

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "matcher": self.matcher,
            "pattern": self.pattern,
            "message": self.message,
            "timeout": self.timeout,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Rule:
        return cls(
            id=data["id"],
            matcher=data["matcher"],
            pattern=data["pattern"],
            message=data["message"],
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
