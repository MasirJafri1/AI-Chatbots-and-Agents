"""Read-only guardrails and tool-call loop limits for the Inventory Assistant."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

# Patterns indicating a request to mutate inventory or execute unsafe DB operations.
_MUTATION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(add|insert|create|update|modify|change|set|edit|adjust|increment|decrement|"
        r"reduce|increase|decrease|restock|replenish|remove|delete|drop|truncate|alter|"
        r"deduct|consume|ship|sell|buy|purchase|order|place\s+an?\s+order)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(insert\s+into|update\s+products|delete\s+from|drop\s+table|alter\s+table)\b",
        re.IGNORECASE,
    ),
)

# Read-only phrasing that may contain words like "order" (e.g., "reorder level").
_SAFE_READ_EXCEPTIONS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\breorder\s+level\b", re.IGNORECASE),
    re.compile(
        r"\b(?:in\s+)?(?:alphabetical|reverse|ascending|descending|numerical|chronological|sort)\s+order\b",
        re.IGNORECASE,
    ),
    re.compile(r"\border\s+(?:by|of)\b", re.IGNORECASE),
)


def is_write_or_mutation_request(query: str) -> tuple[bool, str | None]:
    """Return ``(True, reason)`` if the query asks to modify inventory or data."""
    normalized = query.strip()
    if not normalized:
        return False, None

    cleaned = normalized
    for exc_pat in _SAFE_READ_EXCEPTIONS:
        cleaned = exc_pat.sub("", cleaned)

    for pattern in _MUTATION_PATTERNS:
        match = pattern.search(cleaned)
        if match:
            verb = match.group(0)
            return (
                True,
                f"Unsupported request: this assistant is strictly read-only and cannot "
                f"perform '{verb}' or modify inventory records.",
            )
    return False, None


class ToolCallLimitError(RuntimeError):
    """Raised when the agent exceeds step or repeated-call limits."""


@dataclass
class ToolCallTracker:
    """Enforces maximum tool steps and prevents repeated identical tool calls."""

    max_steps: int = 6
    max_identical_calls: int = 2
    steps: int = 0
    _call_counts: dict[str, int] = field(default_factory=dict)

    def record(self, tool_name: str, arguments: dict[str, Any]) -> None:
        """Record a tool call and raise ``ToolCallLimitError`` if limits are exceeded."""
        self.steps += 1
        if self.steps > self.max_steps:
            raise ToolCallLimitError(
                f"Tool call step limit ({self.max_steps}) exceeded."
            )
        signature = f"{tool_name}:{json.dumps(arguments, sort_keys=True, default=str)}"
        count = self._call_counts.get(signature, 0) + 1
        self._call_counts[signature] = count
        if count > self.max_identical_calls:
            raise ToolCallLimitError(
                f"Repeated identical tool call limit ({self.max_identical_calls}) "
                f"exceeded for {tool_name}."
            )
