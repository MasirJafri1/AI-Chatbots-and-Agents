"""Pydantic models for structured offline voice command intents and routing."""

from typing import Literal, Optional

from pydantic import BaseModel, Field

IntentType = Literal[
    "create_reminder",
    "create_calendar_event",
    "create_note",
    "add_list_item",
    "search_notes",
    "unsupported",
]


class ParsedCommand(BaseModel):
    """Structured intent and extracted arguments for a spoken or typed command."""

    intent: IntentType
    raw_text: str
    confidence: float = Field(ge=0.0, le=1.0)
    needs_clarification: bool = False
    clarification_prompt: Optional[str] = None
    missing_fields: list[str] = Field(default_factory=list)

    title: Optional[str] = None
    date: Optional[str] = None
    time: Optional[str] = None
    duration_minutes: Optional[int] = None
    content: Optional[str] = None
    list_name: Optional[str] = None
    item: Optional[str] = None
    query: Optional[str] = None
    reason: Optional[str] = None


class ToolExecutionResult(BaseModel):
    """Outcome from routing a validated intent to simulated local tools."""

    executed: bool
    tool_name: Optional[str] = None
    status: Literal["executed", "clarification_needed", "unsupported"]
    message: str
    record: Optional[dict] = None
