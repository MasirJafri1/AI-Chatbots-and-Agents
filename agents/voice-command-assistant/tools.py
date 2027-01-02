"""Simulated in-memory tool router (never performs real external actions)."""

from __future__ import annotations

from dataclasses import dataclass, field

from schemas import ParsedCommand, ToolExecutionResult


@dataclass
class SimulatedToolRouter:
    """Routes validated voice intents to isolated local in-memory state."""

    reminders: list[dict] = field(default_factory=list)
    calendar_events: list[dict] = field(default_factory=list)
    notes: list[dict] = field(default_factory=list)
    lists: dict[str, list[str]] = field(default_factory=dict)

    def execute(self, parsed: ParsedCommand) -> ToolExecutionResult:
        if parsed.intent == "unsupported":
            return ToolExecutionResult(
                executed=False,
                status="unsupported",
                message=parsed.reason or "Unsupported command.",
            )

        if parsed.needs_clarification:
            return ToolExecutionResult(
                executed=False,
                status="clarification_needed",
                message=parsed.clarification_prompt or "Additional details are required.",
            )

        if parsed.intent == "create_reminder":
            record = {
                "id": f"rem-{len(self.reminders) + 1}",
                "title": parsed.title,
                "date": parsed.date,
                "time": parsed.time,
            }
            self.reminders.append(record)
            return ToolExecutionResult(
                executed=True,
                tool_name="simulated_reminders.create",
                status="executed",
                message=f"Reminder set: '{parsed.title}' on {parsed.date} at {parsed.time}.",
                record=record,
            )

        if parsed.intent == "create_calendar_event":
            record = {
                "id": f"evt-{len(self.calendar_events) + 1}",
                "title": parsed.title,
                "date": parsed.date,
                "time": parsed.time,
                "duration_minutes": parsed.duration_minutes or 30,
            }
            self.calendar_events.append(record)
            return ToolExecutionResult(
                executed=True,
                tool_name="simulated_calendar.create_event",
                status="executed",
                message=f"Calendar event created: '{parsed.title}' on {parsed.date} at {parsed.time}.",
                record=record,
            )

        if parsed.intent == "create_note":
            record = {
                "id": f"note-{len(self.notes) + 1}",
                "title": parsed.title or "Quick Note",
                "content": parsed.content or "",
            }
            self.notes.append(record)
            return ToolExecutionResult(
                executed=True,
                tool_name="simulated_notes.create",
                status="executed",
                message=f"Note saved: '{record['title']}'.",
                record=record,
            )

        if parsed.intent == "add_list_item":
            list_key = (parsed.list_name or "General").strip()
            bucket = self.lists.setdefault(list_key, [])
            if parsed.item:
                bucket.append(parsed.item)
            record = {"list_name": list_key, "item": parsed.item, "items": list(bucket)}
            return ToolExecutionResult(
                executed=True,
                tool_name="simulated_lists.add_item",
                status="executed",
                message=f"Added '{parsed.item}' to '{list_key}' list.",
                record=record,
            )

        if parsed.intent == "search_notes":
            needle = (parsed.query or "").lower()
            matches = [
                n
                for n in self.notes
                if needle in n["title"].lower() or needle in n["content"].lower()
            ]
            return ToolExecutionResult(
                executed=True,
                tool_name="simulated_notes.search",
                status="executed",
                message=f"Found {len(matches)} matching note(s) for '{parsed.query}'.",
                record={"query": parsed.query, "matches": matches},
            )

        return ToolExecutionResult(
            executed=False,
            status="unsupported",
            message="No matching simulated tool.",
        )
