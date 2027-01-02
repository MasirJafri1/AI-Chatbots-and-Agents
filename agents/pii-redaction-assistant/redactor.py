from __future__ import annotations

import html
import ipaddress
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Iterable

CATEGORY_LABELS: dict[str, str] = {
    "PERSON": "[PERSON]",
    "EMAIL": "[EMAIL]",
    "PHONE": "[PHONE]",
    "IP_ADDRESS": "[IP_ADDRESS]",
    "ID_NUMBER": "[ID_NUMBER]",
}

_CATEGORY_PRIORITY: dict[str, int] = {
    "EMAIL": 5,
    "ID_NUMBER": 4,
    "IP_ADDRESS": 3,
    "PHONE": 2,
    "PERSON": 1,
}

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_IPV4_RE = re.compile(
    r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b"
)
_IPV6_CANDIDATE_RE = re.compile(
    r"(?<![A-Za-z0-9:])(?:[0-9A-Fa-f]{0,4}:){2,7}[0-9A-Fa-f]{0,4}(?![A-Za-z0-9:])"
)
_PHONE_RE = re.compile(
    r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{2,4}\)|\d{2,4})[\s.-]?\d{3,4}[\s.-]?\d{4}(?!\w)"
)
_DATE_RE = re.compile(r"^\d{4}[-/]\d{2}[-/]\d{2}$")

_ID_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"),
    re.compile(r"\b\d{4}[\s-]\d{4}[\s-]\d{4}\b"),
    re.compile(
        r"\b(?:Passport|National\s+ID|Tax\s+ID|Driver'?s?\s+License)\s*(?:#|No\.?|Number|:)\s*([A-Z0-9-]{6,15})\b",
        re.IGNORECASE,
    ),
)

_HONORIFIC_NAME_RE = re.compile(
    r"\b(?:Mr|Mrs|Ms|Miss|Dr|Prof)\.\s+([A-Z][a-z]{1,20}(?:\s+[A-Z][a-z]{1,20}){0,2})\b"
)
_CONTEXT_NAME_RE = re.compile(
    r"\b(?:Contact|Dear|Hi|Hello|From|To|Attn|Regards,)\s+([A-Z][a-z]{1,20}(?:\s+[A-Z][a-z]{1,20}){0,2})\b"
)
_NON_NAME_WORDS = frozenset(
    {
        "Admin",
        "All",
        "Client",
        "Customer",
        "Email",
        "Friday",
        "Information",
        "Monday",
        "Office",
        "Please",
        "Project",
        "Saturday",
        "Server",
        "Sunday",
        "Support",
        "Team",
        "Thursday",
        "Tuesday",
        "User",
        "Wednesday",
    }
)


@dataclass
class Detection:
    start: int
    end: int
    text: str
    category: str
    label: str
    source: str
    enabled: bool = True


@lru_cache(maxsize=1)
def _load_spacy_model():
    try:
        import spacy

        return spacy.load("en_core_web_sm")
    except Exception:
        return None


def _detect_persons(text: str) -> list[Detection]:
    found: list[Detection] = []
    nlp = _load_spacy_model()
    if nlp is not None:
        doc = nlp(text)
        for ent in doc.ents:
            if ent.label_ == "PERSON":
                found.append(
                    Detection(
                        start=ent.start_char,
                        end=ent.end_char,
                        text=ent.text,
                        category="PERSON",
                        label=CATEGORY_LABELS["PERSON"],
                        source="ner",
                    )
                )

    for pattern in (_HONORIFIC_NAME_RE, _CONTEXT_NAME_RE):
        for match in pattern.finditer(text):
            name = match.group(1)
            if name.split()[0] in _NON_NAME_WORDS:
                continue
            found.append(
                Detection(
                    start=match.start(1),
                    end=match.end(1),
                    text=name,
                    category="PERSON",
                    label=CATEGORY_LABELS["PERSON"],
                    source="ner" if nlp is not None else "local-ner-fallback",
                )
            )
    return found


def _detect_patterns(text: str, selected: set[str]) -> list[Detection]:
    found: list[Detection] = []

    if "EMAIL" in selected:
        for m in _EMAIL_RE.finditer(text):
            found.append(
                Detection(m.start(), m.end(), m.group(), "EMAIL", CATEGORY_LABELS["EMAIL"], "pattern")
            )

    if "IP_ADDRESS" in selected:
        for m in _IPV4_RE.finditer(text):
            found.append(
                Detection(
                    m.start(), m.end(), m.group(), "IP_ADDRESS", CATEGORY_LABELS["IP_ADDRESS"], "pattern"
                )
            )
        for m in _IPV6_CANDIDATE_RE.finditer(text):
            candidate = m.group()
            try:
                ipaddress.ip_address(candidate)
            except ValueError:
                continue
            found.append(
                Detection(
                    m.start(), m.end(), candidate, "IP_ADDRESS", CATEGORY_LABELS["IP_ADDRESS"], "pattern"
                )
            )

    if "ID_NUMBER" in selected:
        for pattern in _ID_PATTERNS:
            for m in pattern.finditer(text):
                group_idx = 1 if m.lastindex else 0
                found.append(
                    Detection(
                        m.start(group_idx),
                        m.end(group_idx),
                        m.group(group_idx),
                        "ID_NUMBER",
                        CATEGORY_LABELS["ID_NUMBER"],
                        "pattern",
                    )
                )

    if "PHONE" in selected:
        for m in _PHONE_RE.finditer(text):
            raw = m.group()
            if _DATE_RE.match(raw):
                continue
            digits = sum(ch.isdigit() for ch in raw)
            if 7 <= digits <= 15:
                found.append(
                    Detection(
                        m.start(), m.end(), raw, "PHONE", CATEGORY_LABELS["PHONE"], "pattern"
                    )
                )

    return found


def _resolve_overlaps(detections: list[Detection]) -> list[Detection]:
    ordered = sorted(
        detections,
        key=lambda d: (
            d.start,
            -_CATEGORY_PRIORITY.get(d.category, 0),
            -(d.end - d.start),
        ),
    )
    resolved: list[Detection] = []
    last_end = -1
    for item in ordered:
        if item.start >= last_end:
            resolved.append(item)
            last_end = item.end
    return resolved


def detect_pii(text: str, categories: Iterable[str] | None = None) -> list[Detection]:
    """Detect sensitive personal information locally without external network calls."""
    if not text:
        return []

    selected = set(CATEGORY_LABELS.keys()) if categories is None else set(categories)
    detections = _detect_patterns(text, selected)
    if "PERSON" in selected:
        detections.extend(_detect_persons(text))
    return _resolve_overlaps(detections)


def redact_text(text: str, detections: Iterable[Detection]) -> str:
    """Replace enabled detections in text with their configured redaction labels."""
    active = sorted((d for d in detections if d.enabled), key=lambda d: d.start)
    if not active:
        return text

    parts: list[str] = []
    cursor = 0
    for item in active:
        if item.start < cursor:
            continue
        parts.append(text[cursor : item.start])
        parts.append(item.label)
        cursor = item.end
    parts.append(text[cursor:])
    return "".join(parts)


def highlight_html(text: str, detections: Iterable[Detection]) -> str:
    """Render text as HTML with enabled detections highlighted safely."""
    active = sorted((d for d in detections if d.enabled), key=lambda d: d.start)
    parts: list[str] = []
    cursor = 0
    for item in active:
        if item.start < cursor:
            continue
        parts.append(html.escape(text[cursor : item.start]))
        safe_val = html.escape(text[item.start : item.end])
        safe_cat = html.escape(item.category)
        parts.append(
            f'<mark style="background:#ffe58f;padding:0.1em 0.3em;border-radius:3px;">'
            f'{safe_val} <small style="color:#595959;">[{safe_cat}]</small></mark>'
        )
        cursor = item.end
    parts.append(html.escape(text[cursor:]))
    return "".join(parts).replace("\n", "<br>")
