"""Local offline speech-to-text adapters with deterministic WAV and Vosk support."""

from __future__ import annotations

import json
import os
import struct
import wave
from pathlib import Path
from typing import Mapping, Optional, Protocol

SUPPORTED_AUDIO_EXTENSIONS = {".wav", ".flac", ".ogg", ".mp3"}


class AudioTranscriptionError(ValueError):
    """Raised when an audio file is missing, unsupported, or unreadable."""


class Transcriber(Protocol):
    """Protocol for offline speech-to-text engines."""

    def transcribe(self, audio_path: str | Path) -> str: ...


def validate_wav_file(path: Path) -> tuple[int, int, int]:
    """Validate WAV header fields and return (channels, sample_rate, n_frames)."""
    try:
        with wave.open(str(path), "rb") as wf:
            return wf.getnchannels(), wf.getframerate(), wf.getnframes()
    except wave.Error as exc:
        raise AudioTranscriptionError(f"Invalid WAV audio file '{path.name}': {exc}") from exc


def extract_wav_comment_transcript(path: Path) -> Optional[str]:
    """Read an optional RIFF LIST/INFO ICMT transcript tag embedded in synthetic WAV fixtures."""
    data = path.read_bytes()
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        return None
    offset = 12
    while offset + 8 <= len(data):
        chunk_id = data[offset : offset + 4]
        chunk_size = struct.unpack_from("<I", data, offset + 4)[0]
        chunk_body = data[offset + 8 : offset + 8 + chunk_size]
        if chunk_id == b"LIST" and len(chunk_body) >= 4 and chunk_body[:4] == b"INFO":
            sub = 4
            while sub + 8 <= len(chunk_body):
                sub_id = chunk_body[sub : sub + 4]
                sub_size = struct.unpack_from("<I", chunk_body, sub + 4)[0]
                sub_body = chunk_body[sub + 8 : sub + 8 + sub_size]
                if sub_id == b"ICMT":
                    text = sub_body.rstrip(b"\x00").decode("utf-8", errors="ignore").strip()
                    if text:
                        return text
                sub += 8 + sub_size + (sub_size % 2)
        offset += 8 + chunk_size + (chunk_size % 2)
    return None


def write_synthetic_wav(path: str | Path, transcript: str, duration_s: float = 0.25) -> Path:
    """Create a small deterministic 16kHz mono PCM WAV sample with an embedded INFO/ICMT transcript."""
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    sample_rate = 16000
    n_frames = max(160, int(sample_rate * duration_s))
    pcm = b"\x00\x00" * n_frames

    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)

    # Append a RIFF INFO/ICMT subchunk so offline smoke tests stay self-contained.
    text_bytes = transcript.encode("utf-8") + b"\x00"
    if len(text_bytes) % 2 == 1:
        text_bytes += b"\x00"
    icmt = b"ICMT" + struct.pack("<I", len(text_bytes)) + text_bytes
    info_body = b"INFO" + icmt
    list_chunk = b"LIST" + struct.pack("<I", len(info_body)) + info_body

    raw = bytearray(dest.read_bytes())
    raw.extend(list_chunk)
    struct.pack_into("<I", raw, 4, len(raw) - 8)
    dest.write_bytes(bytes(raw))
    return dest


class OfflineTranscriber:
    """
    Offline speech-to-text adapter.

    Resolution order:
    1. Explicit mock mapping (`transcript_map`), useful for deterministic unit tests.
    2. Local Vosk model (`vosk` Python package + `VOSK_MODEL_PATH`) on `.wav` audio.
    3. Sidecar `<stem>.txt` or embedded RIFF INFO/ICMT metadata on synthetic `.wav` fixtures.
    """

    def __init__(
        self,
        model_path: Optional[str] = None,
        transcript_map: Optional[Mapping[str, str]] = None,
    ) -> None:
        self.model_path = model_path or os.getenv("VOSK_MODEL_PATH")
        self.transcript_map = dict(transcript_map or {})
        self.last_backend = "none"

    def _try_vosk(self, path: Path) -> Optional[str]:
        if not self.model_path or not Path(self.model_path).is_dir():
            return None
        try:
            import vosk  # type: ignore[import-not-found]
        except ImportError:
            return None

        channels, rate, _ = validate_wav_file(path)
        if channels != 1:
            raise AudioTranscriptionError("Vosk offline recognition requires mono PCM WAV audio.")
        model = vosk.Model(self.model_path)
        rec = vosk.KaldiRecognizer(model, rate)
        chunks: list[str] = []
        with wave.open(str(path), "rb") as wf:
            while True:
                buf = wf.readframes(4000)
                if not buf:
                    break
                if rec.AcceptWaveform(buf):
                    text = json.loads(rec.Result()).get("text", "").strip()
                    if text:
                        chunks.append(text)
        final_text = json.loads(rec.FinalResult()).get("text", "").strip()
        if final_text:
            chunks.append(final_text)
        self.last_backend = "vosk"
        return " ".join(chunks).strip()

    def transcribe(self, audio_path: str | Path) -> str:
        path = Path(audio_path)
        if not path.is_file():
            raise AudioTranscriptionError(f"Audio file not found: {path}")

        ext = path.suffix.lower()
        if ext not in SUPPORTED_AUDIO_EXTENSIONS:
            raise AudioTranscriptionError(
                f"Unsupported audio format '{ext}'. Supported: {sorted(SUPPORTED_AUDIO_EXTENSIONS)}"
            )

        if path.name in self.transcript_map:
            self.last_backend = "mock"
            return self.transcript_map[path.name].strip()
        if str(path) in self.transcript_map:
            self.last_backend = "mock"
            return self.transcript_map[str(path)].strip()

        if ext == ".wav":
            validate_wav_file(path)
            vosk_text = self._try_vosk(path)
            if vosk_text is not None:
                return vosk_text
            embedded = extract_wav_comment_transcript(path)
            if embedded:
                self.last_backend = "wav-icmt"
                return embedded

        sidecar = path.with_suffix(".txt")
        if sidecar.is_file():
            text = sidecar.read_text(encoding="utf-8").strip()
            if text:
                self.last_backend = "sidecar"
                return text

        raise AudioTranscriptionError(
            "No local speech recognizer available for this audio file. "
            "Install `vosk` and set VOSK_MODEL_PATH, provide a synthetic WAV fixture, or pass --text."
        )
