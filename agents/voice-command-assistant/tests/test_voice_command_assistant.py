"""Offline unit tests for the Voice Command & Intent Recognition Agent."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

AGENT_DIR = Path(__file__).resolve().parents[1]
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))

import app as voice_app  # noqa: E402
from intent import parse_command  # noqa: E402
from tools import SimulatedToolRouter  # noqa: E402
from transcriber import (  # noqa: E402
    AudioTranscriptionError,
    OfflineTranscriber,
    write_synthetic_wav,
)


class VoiceCommandAssistantTests(unittest.TestCase):
    def test_reminder_relative_date_and_time_resolution(self):
        parsed = parse_command(
            "Remind me to submit my assignment tomorrow at 5 PM.",
            reference_date="2027-01-01",
        )
        self.assertEqual(parsed.intent, "create_reminder")
        self.assertFalse(parsed.needs_clarification)
        self.assertEqual(parsed.title, "Submit my assignment")
        self.assertEqual(parsed.date, "2027-01-02")
        self.assertEqual(parsed.time, "17:00")

    def test_calendar_event_note_list_and_search_tools(self):
        router = SimulatedToolRouter()

        ev = parse_command(
            "Schedule architecture review on 2027-02-10 at 10:30 AM.",
            reference_date="2027-01-01",
        )
        self.assertEqual(ev.intent, "create_calendar_event")
        res_ev = router.execute(ev)
        self.assertTrue(res_ev.executed)
        self.assertEqual(len(router.calendar_events), 1)
        self.assertEqual(router.calendar_events[0]["time"], "10:30")

        note = parse_command("Create a note about Q1 roadmap priorities.")
        self.assertEqual(note.intent, "create_note")
        res_note = router.execute(note)
        self.assertTrue(res_note.executed)

        search = parse_command("Search notes for roadmap.")
        self.assertEqual(search.intent, "search_notes")
        res_search = router.execute(search)
        self.assertEqual(len(res_search.record["matches"]), 1)

        add_item = parse_command("Add almonds to grocery list.")
        self.assertEqual(add_item.intent, "add_list_item")
        res_list = router.execute(add_item)
        self.assertTrue(res_list.executed)
        self.assertEqual(router.lists["Grocery"], ["Almonds"])

    def test_missing_arguments_trigger_clarification(self):
        parsed = parse_command("Remind me to call Priya.")
        self.assertEqual(parsed.intent, "create_reminder")
        self.assertTrue(parsed.needs_clarification)
        self.assertIn("date", parsed.missing_fields)
        self.assertIn("time", parsed.missing_fields)
        self.assertIsNotNone(parsed.clarification_prompt)

        router = SimulatedToolRouter()
        res = router.execute(parsed)
        self.assertFalse(res.executed)
        self.assertEqual(res.status, "clarification_needed")
        self.assertEqual(router.reminders, [])

    def test_unsupported_command_does_not_execute_tools(self):
        parsed = parse_command("Send a real email to professor@example.com")
        self.assertEqual(parsed.intent, "unsupported")
        self.assertFalse(parsed.needs_clarification)
        router = SimulatedToolRouter()
        res = router.execute(parsed)
        self.assertFalse(res.executed)
        self.assertEqual(res.status, "unsupported")

    def test_synthetic_wav_transcription_and_cli_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = write_synthetic_wav(
                Path(tmp) / "sample_reminder.wav",
                "Remind me to submit my assignment tomorrow at 5 PM.",
            )
            stt = OfflineTranscriber()
            text = stt.transcribe(wav_path)
            self.assertEqual(text, "Remind me to submit my assignment tomorrow at 5 PM.")

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = voice_app.main(
                    ["--audio", str(wav_path), "--reference-date", "2027-01-01", "--json"]
                )
            self.assertEqual(rc, 0)
            out = json.loads(buf.getvalue())
            self.assertEqual(out["parsed"]["intent"], "create_reminder")
            self.assertEqual(out["parsed"]["date"], "2027-01-02")
            self.assertEqual(out["parsed"]["time"], "17:00")
            self.assertEqual(out["tool_result"]["status"], "executed")

    def test_invalid_or_missing_audio_raises_error(self):
        stt = OfflineTranscriber()
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.txt"
            bad.write_text("not audio", encoding="utf-8")
            with self.assertRaises(AudioTranscriptionError):
                stt.transcribe(bad)
            with self.assertRaises(AudioTranscriptionError):
                stt.transcribe(Path(tmp) / "missing.wav")


if __name__ == "__main__":
    unittest.main()
