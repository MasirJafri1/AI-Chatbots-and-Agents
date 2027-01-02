"""Persistent conversation metadata and safe exports for the LangGraph chatbot."""
from __future__ import annotations

import json
import re
import sqlite3
import threading
from typing import Any, Iterable

MAX_TITLE_LENGTH = 80


class ConversationStore:
    """Store user-facing titles on a dedicated, synchronized SQLite connection."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection
        self._lock = threading.RLock()
        with self._lock:
            self.connection.execute("""
                CREATE TABLE IF NOT EXISTS conversation_metadata (
                    thread_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)
            self.connection.commit()

    def get_title(self, thread_id: str) -> str | None:
        with self._lock:
            row = self.connection.execute(
                "SELECT title FROM conversation_metadata WHERE thread_id = ?",
                (str(thread_id),),
            ).fetchone()
            return row[0] if row else None

    def save_title(self, thread_id: str, title: str) -> str:
        normalized = title.strip()
        if not normalized:
            raise ValueError("Conversation name cannot be empty.")
        if len(normalized) > MAX_TITLE_LENGTH:
            raise ValueError(
                f"Conversation name must be {MAX_TITLE_LENGTH} characters or fewer."
            )
        with self._lock:
            self.connection.execute("""
                INSERT INTO conversation_metadata (thread_id, title) VALUES (?, ?)
                ON CONFLICT(thread_id) DO UPDATE SET
                    title = excluded.title, updated_at = CURRENT_TIMESTAMP
            """, (str(thread_id), normalized))
            self.connection.commit()
        return normalized


def serialize_messages(messages: Iterable[Any]) -> list[dict[str, Any]]:
    """Preserve user/assistant order and omit internal tool messages."""
    serialized = []
    for message in messages:
        role = {"human": "user", "ai": "assistant"}.get(
            getattr(message, "type", None)
        )
        if role is not None:
            serialized.append({
                "role": role,
                "content": getattr(message, "content", ""),
            })
    return serialized


def safe_filename(title: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", title.strip()).strip("-_")
    return slug[:60] or "conversation"


def build_export(
    thread_id: str,
    title: str,
    messages: Iterable[Any],
    export_format: str,
) -> tuple[str, str, str]:
    items = serialize_messages(messages)
    filename = safe_filename(title)
    if export_format == "json":
        payload = {"thread_id": str(thread_id), "title": title, "messages": items}
        return (
            json.dumps(payload, ensure_ascii=False, indent=2, default=str),
            f"{filename}.json",
            "application/json",
        )
    if export_format == "markdown":
        sections = [f"# {title}", ""]
        for item in items:
            heading = "You" if item["role"] == "user" else "Assistant"
            content = item["content"]
            if not isinstance(content, str):
                content = json.dumps(content, ensure_ascii=False, indent=2, default=str)
            sections.extend([f"## {heading}", "", content, ""])
        return (
            "\n".join(sections).rstrip() + "\n",
            f"{filename}.md",
            "text/markdown",
        )
    raise ValueError("Unsupported export format. Use 'markdown' or 'json'.")
