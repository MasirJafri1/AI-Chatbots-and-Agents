import csv
import io
from http import client as http_client
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock
from urllib import error as urllib_error

import app


class _FakeHTTPResponse:
    def __init__(self, body: bytes):
        self._body = body

    def read(self, size: int = -1) -> bytes:
        return self._body if size < 0 else self._body[:size]

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class FlashcardGenerationTests(unittest.TestCase):
    def setUp(self):
        self.sample_notes = (
            "HTTP caching: Stores reusable copies of responses.\n"
            "DNS is the system that translates domain names into IP addresses.\n"
            "Binary search halves the search interval on each step."
        )

    def test_mock_mode_generates_exact_count_of_valid_cards(self):
        cards = app.generate_flashcards(self.sample_notes, count=3, mode="mock")
        self.assertEqual(len(cards), 3)
        self.assertEqual(cards[0].question, "What is HTTP caching?")
        self.assertEqual(cards[0].answer, "Stores reusable copies of responses.")
        self.assertEqual(cards[1].question, "What is DNS?")
        for card in cards:
            self.assertTrue(card.question.strip())
            self.assertTrue(card.answer.strip())

    def test_mock_mode_handles_more_cards_than_sentences(self):
        cards = app.generate_flashcards("Mitosis: Cell division producing two identical cells.", count=4, mode="mock")
        self.assertEqual(len(cards), 4)
        self.assertEqual(len({card.question for card in cards}), 4)

    def test_mock_mode_handles_single_word_note(self):
        cards = app.generate_flashcards("Entropy", count=1, mode="mock")
        self.assertEqual(len(cards), 1)
        self.assertIn("Entropy", cards[0].answer)

    def test_custom_provider_accepts_object_array_and_code_fence(self):
        expected = [
            {"question": "What is FIFO?", "answer": "First In, First Out."},
            {"question": "What is LIFO?", "answer": "Last In, First Out."},
        ]
        for raw in (
            json.dumps({"cards": expected}),
            json.dumps(expected),
            f"```json\n{json.dumps({'cards': expected})}\n```",
        ):
            with self.subTest(raw=raw[:20]):
                cards = app.generate_flashcards(
                    "Queues and stacks.",
                    count=2,
                    provider=lambda _notes, _count, r=raw: r,
                )
                self.assertEqual([c.to_dict() for c in cards], expected)

    def test_default_provider_mode_reads_env(self):
        with mock.patch.dict(os.environ, {"FLASHCARD_PROVIDER": "mock"}, clear=False):
            cards = app.generate_flashcards("Stack: A LIFO data structure.", count=1)
        self.assertEqual(len(cards), 1)


class InputValidationTests(unittest.TestCase):
    def test_empty_and_whitespace_notes_raise_error(self):
        for bad_notes in ("", "   ", "\n\t\n"):
            with self.subTest(bad_notes=repr(bad_notes)):
                with self.assertRaises(app.FlashcardError):
                    app.generate_flashcards(bad_notes, count=2, mode="mock")

    def test_non_string_and_oversized_notes_raise_error(self):
        with self.assertRaises(app.FlashcardError):
            app.generate_flashcards(None, count=2, mode="mock")  # type: ignore[arg-type]
        with self.assertRaises(app.FlashcardError):
            app.generate_flashcards("a" * (app.MAX_NOTES_CHARS + 1), count=2, mode="mock")

    def test_invalid_counts_raise_error(self):
        for bad_count in (0, -1, app.MAX_CARDS + 1, True, False, 2.5, "3"):
            with self.subTest(bad_count=repr(bad_count)):
                with self.assertRaises(app.FlashcardError):
                    app.generate_flashcards("Valid note.", count=bad_count, mode="mock")  # type: ignore[arg-type]

    def test_unsupported_mode_raises_error(self):
        with self.assertRaises(app.FlashcardError):
            app.generate_flashcards("Valid note.", count=1, mode="unknown")


class MalformedResponseTests(unittest.TestCase):
    def test_malformed_model_responses_are_rejected(self):
        bad_payloads = [
            "",
            "   ",
            "Here are your flashcards as plain text.",
            "{not valid json",
            json.dumps(42),
            json.dumps({"items": []}),
            json.dumps({"cards": "not-a-list"}),
            json.dumps({"cards": []}),
            json.dumps({"cards": ["not-a-dict"]}),
            json.dumps({"cards": [{"question": "Only question"}]}),
            json.dumps({"cards": [{"answer": "Only answer"}]}),
            json.dumps({"cards": [{"question": "  ", "answer": "Valid"}]}),
            json.dumps({"cards": [{"question": "Valid", "answer": ""}]}),
            json.dumps({"cards": [{"question": 123, "answer": "Valid"}]}),
            json.dumps({"cards": [{"question": "Q1", "answer": "A1"}]}),
            json.dumps(
                {
                    "cards": [
                        {"question": "Q1", "answer": "A1"},
                        {"question": "Q2", "answer": "A2"},
                        {"question": "Q3", "answer": "A3"},
                    ]
                }
            ),
        ]
        for raw in bad_payloads:
            with self.subTest(raw=raw[:40]):
                with self.assertRaises(app.FlashcardError):
                    app.parse_flashcards_response(raw, expected_count=2)


class OpenAICompatibleProviderTests(unittest.TestCase):
    def setUp(self):
        env_patcher = mock.patch.dict(os.environ, {}, clear=True)
        env_patcher.start()
        self.addCleanup(env_patcher.stop)

    def test_missing_api_key_raises_error(self):
        with self.assertRaises(app.FlashcardError):
            app.openai_compatible_provider("Notes", 1)

    def test_invalid_base_url_raises_error(self):
        for url in (
            "ftp://example.com/v1",
            "file:///etc/passwd",
            "https://user:pass@example.com/v1",
            "not-a-url",
            "http://[::1/v1",
            "https://example.com:abc/v1",
            "https://example.com:99999/v1",
        ):
            with self.subTest(url=url):
                with self.assertRaises(app.FlashcardError):
                    app.openai_compatible_provider(
                        "Notes", 1, api_key="test-placeholder", base_url=url
                    )

    def test_invalid_timeout_raises_error(self):
        for timeout in (0, -5, "abc", True, "nan", "inf", "-inf", float("nan"), float("inf")):
            with self.subTest(timeout=repr(timeout)):
                with self.assertRaises(app.FlashcardError):
                    app.openai_compatible_provider(
                        "Notes", 1, api_key="test-placeholder", timeout=timeout
                    )

    def test_successful_mocked_http_call(self):
        captured = {}
        expected_content = json.dumps(
            {"cards": [{"question": "What is TLS?", "answer": "Transport Layer Security."}]}
        )
        envelope = json.dumps({"choices": [{"message": {"content": expected_content}}]}).encode("utf-8")

        def fake_urlopen(req, timeout):
            captured["url"] = req.full_url
            captured["auth"] = req.get_header("Authorization")
            captured["timeout"] = timeout
            captured["body"] = json.loads(req.data.decode("utf-8"))
            return _FakeHTTPResponse(envelope)

        content = app.openai_compatible_provider(
            "TLS encrypts network traffic.",
            1,
            api_key="placeholder-key",
            base_url="https://example.invalid/v1/",
            model="test-model",
            timeout=12,
            urlopen=fake_urlopen,
        )
        self.assertEqual(content, expected_content)
        self.assertEqual(captured["url"], "https://example.invalid/v1/chat/completions")
        self.assertEqual(captured["auth"], "Bearer placeholder-key")
        self.assertEqual(captured["timeout"], 12.0)
        self.assertEqual(captured["body"]["model"], "test-model")

    def test_http_error_does_not_leak_api_key(self):
        secret = "placeholder-secret-value"

        def failing_urlopen(req, timeout):
            raise urllib_error.HTTPError(
                req.full_url, 401, f"Unauthorized {secret}", hdrs=None, fp=None
            )

        with self.assertRaises(app.FlashcardError) as ctx:
            app.openai_compatible_provider(
                "Notes", 1, api_key=secret, urlopen=failing_urlopen
            )
        self.assertIn("401", str(ctx.exception))
        self.assertNotIn(secret, str(ctx.exception))

    def test_network_and_malformed_envelope_errors(self):
        def net_error(req, timeout):
            raise urllib_error.URLError("offline")

        with self.assertRaises(app.FlashcardError):
            app.openai_compatible_provider("Notes", 1, api_key="placeholder", urlopen=net_error)

        for body in (b"not-json", json.dumps({}).encode("utf-8"), json.dumps({"choices": [{"message": {"content": ""}}]}).encode("utf-8")):
            with self.subTest(body=body):
                with self.assertRaises(app.FlashcardError):
                    app.openai_compatible_provider(
                        "Notes",
                        1,
                        api_key="placeholder",
                        urlopen=lambda req, timeout, b=body: _FakeHTTPResponse(b),
                    )

    def test_timeout_and_oversized_response_errors(self):
        def timeout_urlopen(req, timeout):
            raise TimeoutError("timed out")

        with self.assertRaises(app.FlashcardError) as timeout_ctx:
            app.openai_compatible_provider("Notes", 1, api_key="placeholder", urlopen=timeout_urlopen)
        self.assertIn("Timed out", str(timeout_ctx.exception))

        oversized = b"x" * (app.MAX_RESPONSE_BYTES + 1)
        with self.assertRaises(app.FlashcardError) as size_ctx:
            app.openai_compatible_provider(
                "Notes",
                1,
                api_key="placeholder",
                urlopen=lambda req, timeout: _FakeHTTPResponse(oversized),
            )
        self.assertIn("maximum allowed size", str(size_ctx.exception))

    def test_incomplete_read_raises_flashcard_error(self):
        def incomplete_urlopen(req, timeout):
            raise http_client.IncompleteRead(b'{"choices":')

        with self.assertRaises(app.FlashcardError) as ctx:
            app.openai_compatible_provider(
                "Notes", 1, api_key="placeholder", urlopen=incomplete_urlopen
            )
        self.assertIn("Incomplete or invalid HTTP response", str(ctx.exception))

    def test_api_key_read_from_environment(self):
        expected_content = json.dumps(
            {"cards": [{"question": "What is IP?", "answer": "Internet Protocol."}]}
        )
        envelope = json.dumps({"choices": [{"message": {"content": expected_content}}]}).encode("utf-8")
        captured = {}

        def fake_urlopen(req, timeout):
            captured["auth"] = req.get_header("Authorization")
            return _FakeHTTPResponse(envelope)

        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "env-placeholder-key"}, clear=True):
            result = app.openai_compatible_provider("IP routes packets.", 1, urlopen=fake_urlopen)

        self.assertEqual(result, expected_content)
        self.assertEqual(captured["auth"], "Bearer env-placeholder-key")


class CLITests(unittest.TestCase):
    def test_cli_text_output_with_inline_notes(self):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with mock.patch("sys.stdout", stdout), mock.patch("sys.stderr", stderr):
            code = app.main(["--notes", "Cache: Stores fast copies.", "--count", "1", "--mode", "mock"])
        self.assertEqual(code, 0)
        self.assertEqual(stderr.getvalue(), "")
        self.assertIn("Card 1", stdout.getvalue())
        self.assertIn("Q: What is Cache?", stdout.getvalue())
        self.assertIn("A: Stores fast copies.", stdout.getvalue())

    def test_cli_json_output_from_sample_notes_file(self):
        sample_file = Path(__file__).resolve().parents[1] / "examples" / "sample_notes.txt"
        stdout = io.StringIO()
        stderr = io.StringIO()
        with mock.patch("sys.stdout", stdout), mock.patch("sys.stderr", stderr):
            code = app.main(
                ["--notes-file", str(sample_file), "--count", "3", "--mode", "mock", "--format", "json"]
            )
        self.assertEqual(code, 0)
        data = json.loads(stdout.getvalue())
        self.assertEqual(len(data["cards"]), 3)
        self.assertEqual(
            data["cards"][2]["question"],
            'According to your notes, what is the key point about "TCP uses a three-way handshake..."?',
        )

    def test_cli_reads_piped_stdin(self):
        stdout = io.StringIO()
        stderr = io.StringIO()
        fake_stdin = io.StringIO("Queue: A FIFO structure.")
        fake_stdin.isatty = lambda: False  # type: ignore[method-assign]
        with mock.patch("sys.stdin", fake_stdin), mock.patch("sys.stdout", stdout), mock.patch("sys.stderr", stderr):
            code = app.main(["--count", "1", "--mode", "mock"])
        self.assertEqual(code, 0)
        self.assertIn("What is Queue?", stdout.getvalue())

    def test_cli_reads_interactive_tty_notes(self):
        stdout = io.StringIO()
        stderr = io.StringIO()
        fake_stdin = io.StringIO("")
        fake_stdin.isatty = lambda: True  # type: ignore[method-assign]
        with (
            mock.patch("sys.stdin", fake_stdin),
            mock.patch("sys.stdout", stdout),
            mock.patch("sys.stderr", stderr),
            mock.patch("builtins.input", side_effect=["Heap: A tree-based structure.", ""]),
        ):
            code = app.main(["--count", "1", "--mode", "mock"])
        self.assertEqual(code, 0)
        self.assertIn("Paste your study notes", stderr.getvalue())
        self.assertIn("What is Heap?", stdout.getvalue())

    def test_cli_rejects_non_utf8_notes_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            bad_file = Path(tmpdir) / "bad.txt"
            bad_file.write_bytes(b"\xff\xfe\x00\x01")
            stdout = io.StringIO()
            stderr = io.StringIO()
            with mock.patch("sys.stdout", stdout), mock.patch("sys.stderr", stderr):
                code = app.main(["--notes-file", str(bad_file), "--count", "1", "--mode", "mock"])
        self.assertEqual(code, 1)
        self.assertIn("UTF-8", stderr.getvalue())

    def test_cli_handles_empty_input_invalid_count_and_missing_file(self):
        for args in (
            ["--notes", "   ", "--count", "2"],
            ["--notes", "Valid notes.", "--count", "0"],
            ["--notes-file", "does-not-exist.txt"],
        ):
            with self.subTest(args=args):
                stdout = io.StringIO()
                stderr = io.StringIO()
                with mock.patch("sys.stdout", stdout), mock.patch("sys.stderr", stderr):
                    code = app.main(args)
                self.assertEqual(code, 1)
                self.assertTrue(stderr.getvalue().startswith("Error:"))

class CSVFormatTests(unittest.TestCase):
    def test_csv_output_has_question_answer_headers(self):
        cards = [
            app.Flashcard(question="What is HTTP caching?", answer="Stores reusable copies."),
            app.Flashcard(question="What is DNS?", answer="Translates domain names."),
        ]

        rows = list(csv.reader(io.StringIO(app.format_flashcards_csv(cards))))

        self.assertEqual(rows[0], ["question", "answer"])
        self.assertEqual(rows[1], ["What is HTTP caching?", "Stores reusable copies."])
        self.assertEqual(rows[2], ["What is DNS?", "Translates domain names."])

    def test_csv_output_escapes_commas_quotes_and_newlines(self):
        cards = [
            app.Flashcard(question="What is a queue, really?", answer='It is "FIFO", first in, first out.'),
            app.Flashcard(question="What spans lines?", answer="Line one\nLine two"),
        ]

        rows = list(csv.reader(io.StringIO(app.format_flashcards_csv(cards))))

        self.assertEqual(rows[1], ["What is a queue, really?", 'It is "FIFO", first in, first out.'])
        self.assertEqual(rows[2], ["What spans lines?", "Line one\nLine two"])

    def test_csv_output_round_trips_unicode(self):
        cards = [
            app.Flashcard(question="What does café mean?", answer="A coffee shop ☕"),
        ]

        rows = list(csv.reader(io.StringIO(app.format_flashcards_csv(cards))))

        self.assertEqual(rows[1], ["What does café mean?", "A coffee shop ☕"])

    def test_cli_csv_output_from_sample_notes_file(self):
        sample_file = Path(__file__).resolve().parents[1] / "examples" / "sample_notes.txt"

        stdout = io.StringIO()
        stderr = io.StringIO()

        with mock.patch("sys.stdout", stdout), mock.patch("sys.stderr", stderr):
            code = app.main(
                ["--notes-file", str(sample_file), "--count", "2", "--mode", "mock", "--format", "csv"]
            )

        self.assertEqual(code, 0)
        self.assertEqual(stderr.getvalue(), "")

        rows = list(csv.reader(io.StringIO(stdout.getvalue())))

        self.assertEqual(rows[0], ["question", "answer"])
        self.assertEqual(len(rows), 3)
    def test_csv_output_neutralizes_formula_injection(self):
        cards = [
            app.Flashcard(question="=1+1", answer="=2"),
            app.Flashcard(question="+100", answer="-5"),
            app.Flashcard(question="@someone", answer="Normal answer"),
        ]

        rows = list(csv.reader(io.StringIO(app.format_flashcards_csv(cards))))

        for row in rows[1:]:
            for cell in row:
                self.assertFalse(cell[:1] in ("=", "+", "-", "@"))

        self.assertEqual(rows[1], ["'=1+1", "'=2"])
        self.assertEqual(rows[2], ["'+100", "'-5"])
        self.assertEqual(rows[3], ["'@someone", "Normal answer"])

    def test_csv_output_uses_unix_line_endings(self):
        cards = [
            app.Flashcard(question="What spans lines?", answer="Line one\nLine two"),
        ]

        text = app.format_flashcards_csv(cards)

        self.assertNotIn("\r", text)

        rows = list(csv.reader(io.StringIO(text)))

        self.assertEqual(rows[1], ["What spans lines?", "Line one\nLine two"])




if __name__ == "__main__":
    unittest.main()
