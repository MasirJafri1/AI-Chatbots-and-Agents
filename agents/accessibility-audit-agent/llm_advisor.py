"""Optional LLM advisor for explaining confirmed accessibility findings.

Uses any OpenAI-compatible chat completions API via Python's stdlib
``urllib.request`` so no heavy SDK is required and offline tests can inject a
mock transport function directly.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Callable

from auditor import AISuggestion, AuditReport, Finding

DEFAULT_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_MODEL = "llama-3.3-70b-versatile"

TransportFn = Callable[[str, dict[str, str], dict[str, object]], dict[str, object]]


def _default_transport(
    url: str,
    headers: dict[str, str],
    payload: dict[str, object],
) -> dict[str, object]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
        return json.loads(resp.read().decode("utf-8"))


def _build_prompt(findings: list[Finding]) -> str:
    items = [
        {
            "finding_id": f.id,
            "rule_id": f.rule_id,
            "severity": f.severity,
            "message": f.message,
            "element_snippet": f.element_snippet,
        }
        for f in findings
    ]
    return (
        "You are a web accessibility specialist. For each confirmed HTML finding below, "
        "return ONLY a JSON object with a 'suggestions' array. Each item must have:\n"
        "- finding_id (matching the input)\n"
        "- explanation (concise plain-English explanation of user impact)\n"
        "- suggested_fix (corrected HTML snippet)\n"
        "Do NOT invent findings or claim legal WCAG compliance.\n\n"
        f"Findings:\n{json.dumps(items, indent=2)}"
    )


def _extract_suggestions(raw_text: str, valid_ids: set[str]) -> list[AISuggestion]:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()
    data = json.loads(cleaned)
    raw_items = data.get("suggestions") if isinstance(data, dict) else data
    if not isinstance(raw_items, list):
        raise ValueError("LLM response did not contain a suggestions list.")
    suggestions: list[AISuggestion] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        fid = str(item.get("finding_id") or "").strip()
        if fid not in valid_ids:
            continue
        explanation = str(item.get("explanation") or "").strip()
        suggested_fix = str(item.get("suggested_fix") or "").strip()
        if explanation and suggested_fix:
            suggestions.append(
                AISuggestion(
                    finding_id=fid,
                    explanation=explanation,
                    suggested_fix=suggested_fix,
                )
            )
    return suggestions


def generate_ai_suggestions(
    report: AuditReport,
    *,
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
    transport: TransportFn | None = None,
) -> AuditReport:
    """Attach advisory AI suggestions without mutating confirmed_findings."""
    if not report.confirmed_findings:
        report.ai_suggestions = []
        report.ai_status = "not_needed_no_findings"
        return report

    key = api_key if api_key is not None else os.getenv("LLM_API_KEY", "").strip()
    if not key and transport is None:
        report.ai_suggestions = []
        report.ai_status = "unavailable: LLM_API_KEY is not configured"
        return report

    endpoint_base = (base_url or os.getenv("LLM_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
    if not endpoint_base.startswith(("https://", "http://")):
        report.ai_suggestions = []
        report.ai_status = "unavailable: LLM_BASE_URL must use http:// or https://"
        return report
    model_name = (model or os.getenv("LLM_MODEL") or DEFAULT_MODEL).strip()
    url = f"{endpoint_base}/chat/completions"
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {key or 'mock-key'}",
    }
    payload: dict[str, object] = {
        "model": model_name,
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": "Respond with valid JSON only."},
            {"role": "user", "content": _build_prompt(report.confirmed_findings)},
        ],
    }

    send = transport or _default_transport
    try:
        response = send(url, headers, payload)
        if not isinstance(response, dict):
            raise ValueError("LLM response must be a JSON object.")
        choices = response.get("choices")
        if not isinstance(choices, list) or not choices:
            raise ValueError("LLM response missing choices.")
        content = choices[0]["message"]["content"]
        valid_ids = {f.id for f in report.confirmed_findings}
        report.ai_suggestions = _extract_suggestions(str(content), valid_ids)
        report.ai_status = f"ok ({model_name})"
    except (
        urllib.error.URLError,
        TimeoutError,
        OSError,
        KeyError,
        TypeError,
        ValueError,
        json.JSONDecodeError,
    ) as exc:
        report.ai_suggestions = []
        report.ai_status = f"unavailable: {exc}"
    return report
