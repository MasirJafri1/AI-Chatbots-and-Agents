import json
import sqlite3
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path

from langgraph_backend.conversation_store import ConversationStore, build_export, safe_filename, serialize_messages


@dataclass
class FakeMessage:
    type: str
    content: object


class ConversationStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "conversations.sqlite"
        self.connection = sqlite3.connect(self.database_path, check_same_thread=False)
        self.store = ConversationStore(self.connection)

    def tearDown(self):
        self.connection.close()
        self.temp_dir.cleanup()

    def test_title_persists_across_connections(self):
        thread_id = "thread-12345678"
        self.assertIsNone(self.store.get_title(thread_id))
        self.assertEqual(self.store.save_title(thread_id, "  Python Doubts  "), "Python Doubts")
        self.connection.close()
        reopened = sqlite3.connect(self.database_path)
        try:
            self.assertEqual(ConversationStore(reopened).get_title(thread_id), "Python Doubts")
        finally:
            reopened.close()

    def test_rejects_empty_and_overlong_titles(self):
        with self.assertRaises(ValueError):
            self.store.save_title("thread-1", "   ")
        with self.assertRaises(ValueError):
            self.store.save_title("thread-1", "x" * 81)

    def test_concurrent_title_updates_are_serialized(self):
        from concurrent.futures import ThreadPoolExecutor

        titles = [f"Conversation {index}" for index in range(20)]
        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(
                lambda title: self.store.save_title("shared-thread", title),
                titles,
            ))
        self.assertEqual(results, titles)
        self.assertIn(self.store.get_title("shared-thread"), titles)

    def test_serialization_preserves_user_assistant_order(self):
        messages = [FakeMessage("human", "Hello"), FakeMessage("ai", "Hi there"),
                    FakeMessage("tool", "internal"), FakeMessage("human", "Next")]
        self.assertEqual(serialize_messages(messages), [
            {"role": "user", "content": "Hello"},
            {"role": "assistant", "content": "Hi there"},
            {"role": "user", "content": "Next"},
        ])

    def test_json_export(self):
        content, filename, mime = build_export("thread-a", "Project Planning",
            [FakeMessage("human", "Plan"), FakeMessage("ai", "Step one")], "json")
        payload = json.loads(content)
        self.assertEqual(payload["thread_id"], "thread-a")
        self.assertEqual(payload["title"], "Project Planning")
        self.assertEqual([m["role"] for m in payload["messages"]], ["user", "assistant"])
        self.assertEqual(filename, "Project-Planning.json")
        self.assertEqual(mime, "application/json")

    def test_markdown_export_preserves_unicode_and_order(self):
        content, filename, mime = build_export("thread-b", "Kannada Notes",
            [FakeMessage("human", "ನಮಸ್ಕಾರ"), FakeMessage("ai", "ಸ್ವಾಗತ")], "markdown")
        self.assertLess(content.index("ನಮಸ್ಕಾರ"), content.index("ಸ್ವಾಗತ"))
        self.assertEqual(filename, "Kannada-Notes.md")
        self.assertEqual(mime, "text/markdown")

    def test_safe_filename_fallback(self):
        self.assertEqual(safe_filename("///"), "conversation")

    def test_unknown_export_format_is_rejected(self):
        with self.assertRaises(ValueError):
            build_export("thread", "Title", [], "csv")


if __name__ == "__main__":
    unittest.main()
