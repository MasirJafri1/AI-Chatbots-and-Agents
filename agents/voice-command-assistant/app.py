"""CLI entry point for the Offline Voice Command & Intent Recognition Agent."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Optional

from intent import parse_command
from schemas import ParsedCommand, ToolExecutionResult
from tools import SimulatedToolRouter
from transcriber import AudioTranscriptionError, OfflineTranscriber, write_synthetic_wav


def run_voice_command(
    *,
    text: Optional[str] = None,
    audio_path: Optional[str | Path] = None,
    reference_date: Optional[str] = None,
    transcriber: Optional[OfflineTranscriber] = None,
    router: Optional[SimulatedToolRouter] = None,
) -> tuple[str, ParsedCommand, ToolExecutionResult]:
    """Transcribe (or use fallback text), classify intent, and dispatch simulated tools."""
    stt = transcriber or OfflineTranscriber()
    if text is not None:
        transcript = text.strip()
    elif audio_path is not None:
        transcript = stt.transcribe(audio_path)
    else:
        raise ValueError("Provide either `text` or `audio_path`.")

    parsed = parse_command(transcript, reference_date=reference_date)
    tool_router = router or SimulatedToolRouter()
    outcome = tool_router.execute(parsed)
    return transcript, parsed, outcome


def generate_demo_samples(output_dir: str | Path) -> list[Path]:
    """Create tiny self-contained WAV fixtures for offline testing without large downloads."""
    samples = {
        "reminder.wav": "Remind me to submit my assignment tomorrow at 5 PM.",
        "calendar_event.wav": "Schedule team sync on 2027-01-15 at 10:30 AM.",
        "add_list.wav": "Add whole milk to shopping list.",
        "clarify_reminder.wav": "Remind me to call Priya.",
        "unsupported.wav": "Send a real email to my professor now.",
    }
    created: list[Path] = []
    base = Path(output_dir)
    for filename, transcript in samples.items():
        created.append(write_synthetic_wav(base / filename, transcript))
    return created


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Offline Voice Command & Intent Recognition Agent"
    )
    parser.add_argument("--audio", help="Path to input audio file (.wav, .mp3, .ogg, .flac)")
    parser.add_argument("--text", help="Direct text command fallback (no audio file needed)")
    parser.add_argument(
        "--reference-date",
        help="ISO date (YYYY-MM-DD) used to resolve relative dates like 'tomorrow'",
    )
    parser.add_argument(
        "--model-path",
        help="Optional local Vosk model directory (overrides VOSK_MODEL_PATH)",
    )
    parser.add_argument(
        "--generate-samples",
        metavar="DIR",
        help="Generate synthetic offline WAV examples inside DIR and exit",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print structured JSON output instead of formatted prose",
    )
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.generate_samples:
        created = generate_demo_samples(args.generate_samples)
        for path in created:
            print(f"Generated sample: {path}")
        return 0

    if not args.audio and args.text is None:
        parser.error("Provide --audio <file> or --text <command> (or --generate-samples <dir>).")

    try:
        stt = OfflineTranscriber(model_path=args.model_path)
        transcript, parsed, outcome = run_voice_command(
            text=args.text,
            audio_path=args.audio,
            reference_date=args.reference_date,
            transcriber=stt,
        )
    except (AudioTranscriptionError, ValueError) as exc:
        print(f"Error: {exc}")
        return 1

    if args.json:
        payload = {
            "transcript": transcript,
            "parsed": parsed.model_dump(),
            "tool_result": outcome.model_dump(),
        }
        print(json.dumps(payload, indent=2))
        return 0

    print(f"Transcript : {transcript}")
    print(f"Intent     : {parsed.intent} (confidence={parsed.confidence:.2f})")
    if parsed.needs_clarification:
        print(f"Clarify    : {parsed.clarification_prompt}")
    else:
        print(f"Result     : [{outcome.status}] {outcome.message}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
