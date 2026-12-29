"""Study Flashcards agent: turn short study notes into Q/A flashcards."""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from http import client as http_client
import io
import json
import math
import os
import re
import sys
from typing import Callable, Sequence
from urllib import error as urllib_error
from urllib import parse as urllib_parse
from urllib import request as urllib_request

MIN_CARDS = 1
MAX_CARDS = 10
DEFAULT_CARDS = 3
MAX_NOTES_CHARS = 8000
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
DEFAULT_TIMEOUT_SECONDS = 30.0
MAX_RESPONSE_BYTES = 1_000_000

_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*\n(.*?)\n```$", re.DOTALL | re.IGNORECASE)
_BULLET_PREFIX_RE = re.compile(r"^(?:[-*•]|\d+[.)])\s+")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_DEFINITION_LINE_RE = re.compile(r"^([^:]{1,60}):\s+(.+)$")
_VERB_SPLIT_RE = re.compile(
    r"^([A-Za-z0-9][A-Za-z0-9\s\-/()]{1,60}?)\s+"
    r"(is|are|refers to|means|consists of)\s+(.+)$",
    re.IGNORECASE,
)


class FlashcardError(ValueError):
    """Raised when input, provider configuration, or model output is invalid."""


@dataclass(frozen=True)
class Flashcard:
    """A single structured question/answer flashcard."""

    question: str
    answer: str

    def to_dict(self) -> dict[str, str]:
        return {"question": self.question, "answer": self.answer}


def validate_notes(notes: str) -> str:
    """Validate and normalize raw study notes."""
    if not isinstance(notes, str):
        raise FlashcardError("Study notes must be text.")
    cleaned = notes.strip()
    if not cleaned:
        raise FlashcardError("Study notes cannot be empty.")
    if len(cleaned) > MAX_NOTES_CHARS:
        raise FlashcardError(
            f"Study notes are too long ({len(cleaned)} chars). "
            f"Keep them under {MAX_NOTES_CHARS} characters."
        )
    return cleaned


def validate_count(count: int) -> int:
    """Validate the requested number of flashcards."""
    if isinstance(count, bool) or not isinstance(count, int):
        raise FlashcardError("Card count must be a whole number.")
    if count < MIN_CARDS or count > MAX_CARDS:
        raise FlashcardError(
            f"Card count must be between {MIN_CARDS} and {MAX_CARDS}."
        )
    return count


def _strip_code_fence(raw_text: str) -> str:
    text = raw_text.strip()
    match = _CODE_FENCE_RE.match(text)
    if match:
        return match.group(1).strip()
    return text


def parse_flashcards_response(raw_text: str, expected_count: int) -> list[Flashcard]:
    """Parse and strictly validate JSON flashcards returned by a provider."""
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise FlashcardError("Model returned an empty response.")

    cleaned = _strip_code_fence(raw_text)
    try:
        payload = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise FlashcardError(
            f"Model returned invalid JSON (line {exc.lineno}, column {exc.colno})."
        ) from exc

    if isinstance(payload, dict):
        if "cards" not in payload:
            raise FlashcardError('Model JSON object must include a "cards" list.')
        raw_cards = payload["cards"]
    elif isinstance(payload, list):
        raw_cards = payload
    else:
        raise FlashcardError(
            'Model output must be a JSON object with a "cards" list or a JSON array.'
        )

    if not isinstance(raw_cards, list):
        raise FlashcardError('The "cards" field must be a list.')
    if not raw_cards:
        raise FlashcardError("Model returned no flashcards.")

    cards: list[Flashcard] = []
    for index, item in enumerate(raw_cards, start=1):
        if not isinstance(item, dict):
            raise FlashcardError(f"Flashcard {index} must be a JSON object.")
        question = item.get("question")
        answer = item.get("answer")
        if not isinstance(question, str) or not question.strip():
            raise FlashcardError(
                f"Flashcard {index} is missing a non-empty string 'question'."
            )
        if not isinstance(answer, str) or not answer.strip():
            raise FlashcardError(
                f"Flashcard {index} is missing a non-empty string 'answer'."
            )
        cards.append(Flashcard(question=question.strip(), answer=answer.strip()))

    if len(cards) != expected_count:
        raise FlashcardError(
            f"Model returned {len(cards)} flashcards, expected {expected_count}."
        )
    return cards


def _extract_facts(notes: str) -> list[str]:
    """Extract clean lines/sentences from pasted notes for deterministic mock mode."""
    facts: list[str] = []
    for raw_line in notes.splitlines():
        line = _BULLET_PREFIX_RE.sub("", raw_line.strip()).strip()
        if not line:
            continue
        if _DEFINITION_LINE_RE.match(line):
            facts.append(line)
            continue
        for sentence in _SENTENCE_SPLIT_RE.split(line):
            cleaned = sentence.strip()
            if cleaned:
                facts.append(cleaned)
    return facts or [notes.strip()]


def _topic_hint(fact: str) -> str:
    words = fact.split()
    snippet_words = words[:6]
    # Avoid cutting mid-parenthetical (e.g. "(SYN...") when earlier words exist.
    for idx, word in enumerate(snippet_words):
        if "(" in word and ")" not in word and idx > 0:
            snippet_words = snippet_words[:idx]
            break
    snippet = " ".join(snippet_words).rstrip(".,;:(\"'")
    return f"{snippet}..." if len(words) > len(snippet_words) else snippet


def _fact_to_card(fact: str) -> dict[str, str]:
    def_match = _DEFINITION_LINE_RE.match(fact)
    if def_match:
        term = def_match.group(1).strip()
        definition = def_match.group(2).strip()
        if term.lower().startswith(("what", "why", "how", "when", "where", "who")):
            question = term if term.endswith("?") else f"{term}?"
        else:
            question = f"What is {term}?"
        return {"question": question, "answer": definition}

    verb_match = _VERB_SPLIT_RE.match(fact)
    if verb_match:
        subject = verb_match.group(1).strip()
        verb = verb_match.group(2).strip().lower()
        if len(subject.split()) <= 8:
            if verb == "are":
                question = f"What are {subject}?"
            elif verb == "refers to":
                question = f"What does {subject} refer to?"
            elif verb == "means":
                question = f"What does {subject} mean?"
            elif verb == "consists of":
                question = f"What does {subject} consist of?"
            else:
                question = f"What is {subject}?"
            return {"question": question, "answer": fact}

    hint = _topic_hint(fact)
    return {
        "question": f'According to your notes, what is the key point about "{hint}"?',
        "answer": fact,
    }


def mock_provider(notes: str, count: int) -> str:
    """Offline deterministic provider that builds JSON flashcards from notes."""
    facts = _extract_facts(notes)
    cards: list[dict[str, str]] = []
    seen_questions: set[str] = set()

    for idx in range(count):
        fact = facts[idx % len(facts)]
        cycle = idx // len(facts)
        card = _fact_to_card(fact)
        question = card["question"]

        if cycle > 0 or question in seen_questions:
            hint = _topic_hint(fact)
            if cycle == 1:
                question = f'Recall check: how do your notes describe "{hint}"?'
            else:
                question = f'Review prompt {idx + 1}: explain the note on "{hint}".'

        seen_questions.add(question)
        cards.append({"question": question, "answer": card["answer"]})

    return json.dumps({"cards": cards})


def _validate_base_url(base_url: str) -> str:
    cleaned = base_url.strip().rstrip("/")
    try:
        parsed = urllib_parse.urlparse(cleaned)
        _ = parsed.port
    except ValueError as exc:
        raise FlashcardError(
            "OPENAI_BASE_URL must be a valid http:// or https:// URL."
        ) from exc
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise FlashcardError(
            "OPENAI_BASE_URL must be a valid http:// or https:// URL."
        )
    if parsed.username or parsed.password:
        raise FlashcardError(
            "OPENAI_BASE_URL must not include embedded credentials."
        )
    return cleaned


def _parse_timeout(raw_timeout: float | str | None) -> float:
    if raw_timeout is None:
        raw_value = os.environ.get("OPENAI_TIMEOUT_SECONDS", "").strip()
        if not raw_value:
            return DEFAULT_TIMEOUT_SECONDS
        raw_timeout = raw_value
    if isinstance(raw_timeout, bool):
        raise FlashcardError("OPENAI_TIMEOUT_SECONDS must be a positive number.")
    try:
        timeout = float(raw_timeout)
    except (TypeError, ValueError) as exc:
        raise FlashcardError(
            "OPENAI_TIMEOUT_SECONDS must be a positive number."
        ) from exc
    if not math.isfinite(timeout) or timeout <= 0:
        raise FlashcardError(
            "OPENAI_TIMEOUT_SECONDS must be a finite number greater than zero."
        )
    return timeout


def openai_compatible_provider(
    notes: str,
    count: int,
    *,
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
    timeout: float | str | None = None,
    urlopen: Callable[..., object] | None = None,
) -> str:
    """Call an OpenAI-compatible Chat Completions endpoint for flashcards."""
    resolved_key = (
        api_key if api_key is not None else os.environ.get("OPENAI_API_KEY", "")
    ).strip()
    if not resolved_key:
        raise FlashcardError(
            "OPENAI_API_KEY is required when using --mode openai. "
            "Use --mode mock for offline testing."
        )

    raw_base_url = (
        base_url
        if base_url is not None
        else os.environ.get("OPENAI_BASE_URL", DEFAULT_OPENAI_BASE_URL)
    )
    resolved_base_url = _validate_base_url(raw_base_url)

    resolved_model = (
        model
        if model is not None
        else os.environ.get("OPENAI_MODEL", DEFAULT_OPENAI_MODEL)
    ).strip()
    if not resolved_model:
        raise FlashcardError("OPENAI_MODEL cannot be empty.")

    resolved_timeout = _parse_timeout(timeout)

    system_prompt = (
        "You create concise study flashcards grounded strictly in the provided notes. "
        'Respond ONLY with valid JSON matching {"cards": [{"question": "...", "answer": "..."}]}. '
        "Return the exact requested number of cards. Do not include markdown or extra text."
    )
    user_prompt = (
        f"Create exactly {count} question/answer flashcards from these study notes:\n\n"
        f"{notes}"
    )
    payload = {
        "model": resolved_model,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }

    endpoint = f"{resolved_base_url}/chat/completions"
    req = urllib_request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {resolved_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    opener = urlopen or urllib_request.urlopen
    try:
        with opener(req, timeout=resolved_timeout) as response:
            raw_bytes = response.read(MAX_RESPONSE_BYTES + 1)
    except urllib_error.HTTPError as exc:
        raise FlashcardError(
            f"Provider returned HTTP {exc.code}."
        ) from exc
    except TimeoutError as exc:
        raise FlashcardError(
            "Timed out waiting for the flashcard provider."
        ) from exc
    except urllib_error.URLError as exc:
        raise FlashcardError(
            "Could not reach the flashcard provider. Check your network and OPENAI_BASE_URL."
        ) from exc
    except http_client.HTTPException as exc:
        raise FlashcardError(
            "Incomplete or invalid HTTP response from the flashcard provider."
        ) from exc
    except OSError as exc:
        raise FlashcardError(
            "Network error while calling the flashcard provider."
        ) from exc

    if len(raw_bytes) > MAX_RESPONSE_BYTES:
        raise FlashcardError("Provider response exceeded the maximum allowed size.")

    try:
        body = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FlashcardError("Provider returned unreadable JSON.") from exc

    try:
        content = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise FlashcardError(
            "Provider response did not include choices[0].message.content."
        ) from exc

    if not isinstance(content, str) or not content.strip():
        raise FlashcardError("Provider returned empty message content.")
    return content


def generate_flashcards(
    notes: str,
    count: int = DEFAULT_CARDS,
    *,
    mode: str | None = None,
    provider: Callable[[str, int], str] | None = None,
) -> list[Flashcard]:
    """Validate inputs, call the selected provider, and validate returned cards."""
    cleaned_notes = validate_notes(notes)
    validated_count = validate_count(count)

    if provider is not None:
        selected_provider = provider
    else:
        resolved_mode = (
            mode if mode is not None else os.environ.get("FLASHCARD_PROVIDER", "mock")
        ).strip().lower()
        if resolved_mode == "mock":
            selected_provider = mock_provider
        elif resolved_mode == "openai":
            selected_provider = openai_compatible_provider
        else:
            raise FlashcardError(
                f"Unsupported provider mode '{resolved_mode}'. Use 'mock' or 'openai'."
            )

    raw_response = selected_provider(cleaned_notes, validated_count)
    return parse_flashcards_response(raw_response, expected_count=validated_count)


def format_flashcards_text(cards: Sequence[Flashcard]) -> str:
    """Format flashcards as a readable numbered Q/A list."""
    blocks = [
        f"Card {index}\nQ: {card.question}\nA: {card.answer}"
        for index, card in enumerate(cards, start=1)
    ]
    return "\n\n".join(blocks)


def format_flashcards_json(cards: Sequence[Flashcard]) -> str:
    """Format flashcards as pretty-printed JSON."""
    return json.dumps({"cards": [card.to_dict() for card in cards]}, indent=2)

_FORMULA_PREFIXES = ("=", "+", "-", "@")


def _sanitize_csv_value(value: str) -> str:
    """Prefix values that spreadsheets would read as formulas.

    A leading =, +, - or @ (even after leading spaces/tabs) makes a
    spreadsheet calculate the cell instead of showing the text. Prefixing
    with a single quote keeps the original text visible as plain text.
    """

    if value.lstrip(" \t").startswith(_FORMULA_PREFIXES):
        return "'" + value

    return value



def format_flashcards_csv(cards: Sequence[Flashcard]) -> str:
    """Format flashcards as CSV with question/answer headers."""
    

    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["question", "answer"])

    for card in cards:
        writer.writerow(
            [_sanitize_csv_value(card.question), _sanitize_csv_value(card.answer)]
        )

    return buffer.getvalue()

def _read_notes_file(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return handle.read()
    except OSError as exc:
        raise FlashcardError(f"Could not read notes file '{path}': {exc.strerror or exc}") from exc
    except UnicodeDecodeError as exc:
        raise FlashcardError(f"Notes file '{path}' must be UTF-8 encoded text.") from exc


def _read_interactive_notes() -> str:
    print(
        "Paste your study notes below (press Enter on a blank line when finished):",
        file=sys.stderr,
    )
    lines: list[str] = []
    while True:
        try:
            line = input()
        except EOFError:
            break
        if not line.strip():
            break
        lines.append(line)
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Turn short study notes into structured question/answer flashcards."
    )
    input_group = parser.add_mutually_exclusive_group()
    input_group.add_argument(
        "--notes",
        help="Study notes text pasted directly on the command line.",
    )
    input_group.add_argument(
        "--notes-file",
        help="Path to a UTF-8 text file containing study notes.",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=DEFAULT_CARDS,
        help=f"Number of flashcards to generate ({MIN_CARDS}-{MAX_CARDS}, default: {DEFAULT_CARDS}).",
    )
    parser.add_argument(
        "--mode",
        help="Provider mode: 'mock' (offline default) or 'openai' (OpenAI-compatible API). Defaults to FLASHCARD_PROVIDER env var or 'mock'.",
    )
    parser.add_argument(
        "--format",
        dest="output_format",
        choices=("text", "json", "csv"),
        default="text",
        help="Output format (default: text).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.notes is not None:
            notes = args.notes
        elif args.notes_file is not None:
            notes = _read_notes_file(args.notes_file)
        elif sys.stdin.isatty():
            notes = _read_interactive_notes()
        else:
            notes = sys.stdin.read()

        cards = generate_flashcards(notes, count=args.count, mode=args.mode)
    except FlashcardError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.output_format == "json":
        print(format_flashcards_json(cards))
    elif args.output_format == "csv":
        print(format_flashcards_csv(cards), end="")
    else:
        print(format_flashcards_text(cards))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
