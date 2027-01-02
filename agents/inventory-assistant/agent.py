"""Tool-calling Inventory Assistant agent orchestration."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from db import DEFAULT_DB_PATH
from guardrails import ToolCallLimitError, ToolCallTracker, is_write_or_mutation_request
from providers import BaseToolCallingProvider, OfflineMockProvider, _explicit_category, format_tool_answer
from tools import execute_tool, get_openai_tool_specs

SYSTEM_PROMPT = (
    "You are a strictly read-only Inventory Management AI Assistant. "
    "Answer inventory questions ONLY using the provided read-only tools and actual "
    "database results. Never invent product names, SKUs, prices, or stock quantities. "
    "If a product or category is not found, state that clearly. "
    "Politely refuse any request to add, update, delete, order, purchase, or modify "
    "inventory records."
)


@dataclass
class ExecutedToolCall:
    """Record of a tool invocation and its structured result."""

    name: str
    arguments: dict[str, Any]
    result: dict[str, Any]


@dataclass
class AgentResult:
    """Final response and audit trail from a single agent run."""

    answer: str
    tool_calls: list[ExecutedToolCall] = field(default_factory=list)
    stopped_reason: str = "completed"


class InventoryAgent:
    """Coordinates tool selection, read-only execution, and grounded responses."""

    def __init__(
        self,
        db_path: Path = DEFAULT_DB_PATH,
        provider: BaseToolCallingProvider | None = None,
        max_steps: int = 6,
        max_identical_calls: int = 2,
    ) -> None:
        self.db_path = Path(db_path)
        self.provider = provider or OfflineMockProvider()
        self.max_steps = max_steps
        self.max_identical_calls = max_identical_calls
        self.tool_specs = get_openai_tool_specs()

    def ask(self, query: str) -> AgentResult:
        """Process a natural-language inventory query and return a grounded answer."""
        cleaned = query.strip()
        if not cleaned:
            return AgentResult(
                answer="Please enter an inventory question.",
                stopped_reason="empty_query",
            )

        blocked, reason = is_write_or_mutation_request(cleaned)
        if blocked and reason:
            return AgentResult(answer=reason, stopped_reason="blocked_write_request")

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": cleaned},
        ]
        tracker = ToolCallTracker(
            max_steps=self.max_steps,
            max_identical_calls=self.max_identical_calls,
        )
        executed: list[ExecutedToolCall] = []

        for _ in range(self.max_steps):
            response = self.provider.next_step(messages, self.tool_specs)
            if not response.tool_calls:
                # A provider's prose is never evidence of stock, prices, or totals.
                # Render every actual tool result, including errors and not-found results.
                answer = "\n\n".join(
                    format_tool_answer(call.name, call.result) for call in executed
                ) or (
                    "I am a read-only inventory assistant. No inventory data was retrieved. "
                    "Try asking for a product, stock quantity, category summary, or total value."
                )
                return AgentResult(
                    answer=answer,
                    tool_calls=executed,
                    stopped_reason="completed",
                )

            messages.append(
                {
                    "role": "assistant",
                    "content": response.content or None,
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.name,
                                "arguments": json.dumps(tc.arguments),
                            },
                        }
                        for tc in response.tool_calls
                    ],
                }
            )

            for tc in response.tool_calls:
                arguments = dict(tc.arguments)
                scope = _explicit_category(cleaned)
                if scope is not None and tc.name in {
                    "get_category_summary", "get_inventory_value", "list_low_stock_items"
                }:
                    # Do not let an omitted or incorrect provider filter silently
                    # widen an explicit request to the entire inventory.
                    arguments["category"] = scope
                try:
                    tracker.record(tc.name, arguments)
                except ToolCallLimitError as exc:
                    return AgentResult(
                        answer=(
                            f"Stopped to prevent excessive or repeated tool calls: {exc}"
                        ),
                        tool_calls=executed,
                        stopped_reason="tool_limit_exceeded",
                    )

                if tc.argument_error:
                    result = {"status": "error", "error": tc.argument_error}
                else:
                    result = execute_tool(tc.name, arguments, db_path=self.db_path)
                executed.append(
                    ExecutedToolCall(name=tc.name, arguments=arguments, result=result)
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "name": tc.name,
                        "content": json.dumps(result),
                    }
                )

        return AgentResult(
            answer="Stopped after reaching the maximum reasoning step limit.",
            tool_calls=executed,
            stopped_reason="max_steps_reached",
        )
