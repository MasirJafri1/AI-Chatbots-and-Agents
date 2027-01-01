"""Deterministic offline intent classifier, argument extractor, and clarification detector."""

from __future__ import annotations

import datetime as dt
import re
from typing import Optional

from schemas import ParsedCommand

WEEKDAYS = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}

TIME_RE = re.compile(
    r"\b(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?\b",
    re.IGNORECASE,
)

ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")

DATE_PHRASE_RE = re.compile(
    r"\b(?:on\s+)?(today|tomorrow|next\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)|"
    r"on\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)|\d{4}-\d{2}-\d{2})\b",
    re.IGNORECASE,
)


def parse_reference_date(reference_date: Optional[str | dt.date]) -> dt.date:
    """Resolve an optional ISO reference date, defaulting to today."""
    if reference_date is None:
        return dt.date.today()
    if isinstance(reference_date, dt.date):
        return reference_date
    return dt.date.fromisoformat(reference_date.strip())


def extract_date(text: str, ref_date: dt.date) -> tuple[Optional[str], str]:
    """Extract an ISO-8601 date string and return (date_iso, remaining_text)."""
    iso_match = ISO_DATE_RE.search(text)
    if iso_match:
        return iso_match.group(1), (text[: iso_match.start()] + " " + text[iso_match.end() :]).strip()

    lowered = text.lower()
    if re.search(r"\btomorrow\b", lowered):
        cleaned = re.sub(r"\btomorrow\b", " ", text, count=1, flags=re.IGNORECASE)
        return (ref_date + dt.timedelta(days=1)).isoformat(), cleaned.strip()

    if re.search(r"\btoday\b", lowered):
        cleaned = re.sub(r"\btoday\b", " ", text, count=1, flags=re.IGNORECASE)
        return ref_date.isoformat(), cleaned.strip()

    next_day = re.search(
        r"\b(?:next|on)\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
        text,
        re.IGNORECASE,
    )
    if next_day:
        target = WEEKDAYS[next_day.group(1).lower()]
        delta = (target - ref_date.weekday()) % 7
        if delta == 0:
            delta = 7
        cleaned = (text[: next_day.start()] + " " + text[next_day.end() :]).strip()
        return (ref_date + dt.timedelta(days=delta)).isoformat(), cleaned

    return None, text


def extract_time(text: str) -> tuple[Optional[str], str]:
    """Extract normalized 24h HH:MM time from text and return (time_str, remaining_text)."""
    for match in TIME_RE.finditer(text):
        hour = int(match.group(1))
        minute = int(match.group(2) or 0)
        meridiem = (match.group(3) or "").lower().replace(".", "")
        if not meridiem and match.group(2) is None and not match.group(0).lower().startswith("at "):
            # Avoid misreading bare numbers like "buy 2 apples" as a time.
            continue
        if minute > 59:
            continue
        if meridiem == "pm" and 1 <= hour <= 11:
            hour += 12
        elif meridiem == "am" and hour == 12:
            hour = 0
        if hour > 23:
            continue
        cleaned = (text[: match.start()] + " " + text[match.end() :]).strip()
        return f"{hour:02d}:{minute:02d}", cleaned

    lowered = text.lower()
    if re.search(r"\bnoon\b", lowered):
        cleaned = re.sub(r"\b(?:at\s+)?noon\b", " ", text, count=1, flags=re.IGNORECASE)
        return "12:00", cleaned.strip()
    if re.search(r"\bmidnight\b", lowered):
        cleaned = re.sub(r"\b(?:at\s+)?midnight\b", " ", text, count=1, flags=re.IGNORECASE)
        return "00:00", cleaned.strip()
    return None, text


def _clean_phrase(text: str) -> str:
    cleaned = re.sub(r"[\s.,;!?]+$", "", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return ""
    return cleaned[0].upper() + cleaned[1:]


def parse_command(
    transcript: str,
    reference_date: Optional[str | dt.date] = None,
) -> ParsedCommand:
    """
    Classify a voice transcript into a structured intent and detect missing slots.
    """
    raw = transcript.strip()
    if not raw:
        return ParsedCommand(
            intent="unsupported",
            raw_text="",
            confidence=0.0,
            needs_clarification=True,
            missing_fields=["command"],
            clarification_prompt="I did not catch any command. Please repeat what you would like to do.",
        )

    normalized = re.sub(r"[.!?;]+$", "", raw).strip()
    ref_date = parse_reference_date(reference_date)
    lower = normalized.lower()

    # 1. Search notes
    search_match = re.match(
        r"^(?:search|find|look\s+up)\s+(?:my\s+)?notes?(?:\s+(?:for|about)\s*(.*))?$",
        lower,
    )
    if search_match:
        query_raw = normalized[search_match.start(1) :] if search_match.group(1) else ""
        query = _clean_phrase(query_raw)
        if not query:
            return ParsedCommand(
                intent="search_notes",
                raw_text=raw,
                confidence=0.88,
                needs_clarification=True,
                missing_fields=["query"],
                clarification_prompt="What keyword or topic should I search your notes for?",
            )
        return ParsedCommand(
            intent="search_notes",
            raw_text=raw,
            confidence=0.95,
            query=query,
        )

    # 2. Add item to list
    list_match = re.match(
        r"^add\s+(.*?)\s+to\s+(?:my\s+|the\s+)?(.+?)(?:\s+list)?$",
        normalized,
        re.IGNORECASE,
    )
    if list_match:
        item = _clean_phrase(list_match.group(1))
        list_name = _clean_phrase(list_match.group(2))
        missing: list[str] = []
        if not item:
            missing.append("item")
        if not list_name:
            missing.append("list_name")
        if missing:
            return ParsedCommand(
                intent="add_list_item",
                raw_text=raw,
                confidence=0.85,
                needs_clarification=True,
                missing_fields=missing,
                clarification_prompt="Please tell me both the item to add and which list to update.",
                list_name=list_name or None,
                item=item or None,
            )
        return ParsedCommand(
            intent="add_list_item",
            raw_text=raw,
            confidence=0.94,
            list_name=list_name,
            item=item,
        )

    # Bare "add item" without target list -> ask clarification
    if re.match(r"^add\s+(?:an?\s+)?item\b|^add\s+to\s+(?:my\s+|the\s+)?list\b", lower):
        return ParsedCommand(
            intent="add_list_item",
            raw_text=raw,
            confidence=0.8,
            needs_clarification=True,
            missing_fields=["item", "list_name"],
            clarification_prompt="What item would you like to add, and to which list?",
        )

    # 3. Create note
    note_match = re.match(
        r"^(?:create|take|write|make)\s+(?:a\s+)?note(?:\s+(?:titled|called)\s+([^:]+?))?(?::|\s+(?:about|that|saying)\s+|\s+)?(.*)$",
        raw,
        re.IGNORECASE,
    )
    if note_match and re.search(r"\bnote\b", lower):
        explicit_title = _clean_phrase(note_match.group(1) or "")
        body = _clean_phrase(note_match.group(2) or "")
        if not body and not explicit_title:
            return ParsedCommand(
                intent="create_note",
                raw_text=raw,
                confidence=0.86,
                needs_clarification=True,
                missing_fields=["content"],
                clarification_prompt="What would you like me to write in the note?",
            )
        title = explicit_title or (body[:40] if body else "Quick Note")
        content = body or explicit_title
        return ParsedCommand(
            intent="create_note",
            raw_text=raw,
            confidence=0.93,
            title=title,
            content=content,
        )

    # 4. Create reminder
    if re.match(r"^(?:remind\s+me|create\s+(?:a\s+)?reminder|set\s+(?:a\s+)?reminder)\b", lower):
        rest = re.sub(
            r"^(?:remind\s+me\s+(?:to\s+)?|create\s+(?:a\s+)?reminder\s+(?:to\s+)?|set\s+(?:a\s+)?reminder\s+(?:to\s+)?)",
            "",
            raw,
            flags=re.IGNORECASE,
        )
        date_val, without_date = extract_date(rest, ref_date)
        time_val, without_time = extract_time(without_date)
        title = _clean_phrase(without_time)
        missing = []
        if not title:
            missing.append("title")
        if not date_val:
            missing.append("date")
        if not time_val:
            missing.append("time")

        if missing:
            return ParsedCommand(
                intent="create_reminder",
                raw_text=raw,
                confidence=0.86,
                needs_clarification=True,
                missing_fields=missing,
                clarification_prompt=(
                    f"To set your reminder, please provide: {', '.join(missing)}."
                ),
                title=title or None,
                date=date_val,
                time=time_val,
            )

        return ParsedCommand(
            intent="create_reminder",
            raw_text=raw,
            confidence=0.96,
            title=title,
            date=date_val,
            time=time_val,
        )

    # 5. Create calendar event
    if re.match(
        r"^(?:schedule|create\s+(?:a\s+)?(?:calendar\s+)?(?:event|meeting)|book\s+(?:a\s+)?meeting)\b",
        lower,
    ):
        rest = re.sub(
            r"^(?:schedule\s+(?:a\s+|an\s+)?(?:calendar\s+)?(?:event|meeting)?\s*|create\s+(?:a\s+)?(?:calendar\s+)?(?:event|meeting)\s*|book\s+(?:a\s+)?meeting\s*)",
            "",
            raw,
            flags=re.IGNORECASE,
        )
        date_val, without_date = extract_date(rest, ref_date)
        time_val, without_time = extract_time(without_date)
        without_time = re.sub(r"^(?:with|for|about|on)\s+", "", without_time, flags=re.IGNORECASE)
        title = _clean_phrase(without_time)

        missing = []
        if not title:
            missing.append("title")
        if not date_val:
            missing.append("date")
        if not time_val:
            missing.append("time")

        if missing:
            return ParsedCommand(
                intent="create_calendar_event",
                raw_text=raw,
                confidence=0.85,
                needs_clarification=True,
                missing_fields=missing,
                clarification_prompt=(
                    f"To schedule that event, please specify: {', '.join(missing)}."
                ),
                title=title or None,
                date=date_val,
                time=time_val,
            )

        return ParsedCommand(
            intent="create_calendar_event",
            raw_text=raw,
            confidence=0.95,
            title=title,
            date=date_val,
            time=time_val,
            duration_minutes=30,
        )

    # 6. Unsupported fallback
    return ParsedCommand(
        intent="unsupported",
        raw_text=raw,
        confidence=0.9,
        needs_clarification=False,
        reason=(
            "Unsupported command. Supported intents: create_reminder, create_calendar_event, "
            "create_note, add_list_item, and search_notes."
        ),
    )
