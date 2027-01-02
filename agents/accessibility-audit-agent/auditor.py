"""Deterministic static HTML accessibility auditor.

Parses supplied HTML strictly as untrusted data using Python's stdlib
``html.parser`` backend via BeautifulSoup. Uploaded HTML and embedded scripts
are never executed.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from typing import Any

from bs4 import BeautifulSoup, Tag

MAX_HTML_BYTES = 2 * 1024 * 1024  # 2 MiB safety cap for static parsing
SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}

DISCLAIMER = (
    "This automated audit performs a limited set of static HTML checks and "
    "does NOT guarantee WCAG conformance or legal accessibility compliance. "
    "Manual testing with assistive technologies and keyboard navigation is required."
)

UNSUPPORTED_CHECKS: list[str] = [
    "External CSS stylesheets, @import rules, and full CSS cascade/inheritance.",
    "JavaScript-rendered DOM updates, SPA navigation, and runtime ARIA state changes.",
    "Keyboard focus order, visible focus indicators, and focus traps.",
    "Screen-reader announcement quality and live region behavior.",
    "Quality/accuracy of non-empty alt text, link labels, and captions/transcripts.",
    "Background images, CSS gradients, opacity compositing, and pseudo-elements for contrast.",
    "Complex ARIA widget semantics (tabs, dialogs, grids, comboboxes).",
    "Document zoom, reflow, motion/animation preferences, and touch target sizes.",
]

NAMED_COLORS: dict[str, tuple[int, int, int]] = {
    "black": (0, 0, 0),
    "white": (255, 255, 255),
    "red": (255, 0, 0),
    "green": (0, 128, 0),
    "blue": (0, 0, 255),
    "yellow": (255, 255, 0),
    "cyan": (0, 255, 255),
    "magenta": (255, 0, 255),
    "gray": (128, 128, 128),
    "grey": (128, 128, 128),
    "lightgray": (211, 211, 211),
    "lightgrey": (211, 211, 211),
    "darkgray": (169, 169, 169),
    "darkgrey": (169, 169, 169),
    "silver": (192, 192, 192),
    "navy": (0, 0, 128),
    "maroon": (128, 0, 0),
    "purple": (128, 0, 128),
    "teal": (0, 128, 128),
    "olive": (128, 128, 0),
    "lime": (0, 255, 0),
    "orange": (255, 165, 0),
    "pink": (255, 192, 203),
    "brown": (165, 42, 42),
    "darkblue": (0, 0, 139),
    "darkgreen": (0, 100, 0),
    "darkred": (139, 0, 0),
    "lightblue": (173, 216, 230),
    "lightgreen": (144, 238, 144),
    "lightyellow": (255, 255, 224),
    "whitesmoke": (245, 245, 245),
    "gainsboro": (220, 220, 220),
    "dimgray": (105, 105, 105),
    "dimgrey": (105, 105, 105),
    "slategray": (112, 128, 144),
    "slategrey": (112, 128, 144),
    "rebeccapurple": (102, 51, 153),
}

_FORM_TAGS = {"input", "select", "textarea"}
_EXEMPT_INPUT_TYPES = {"hidden", "submit", "button", "reset", "image"}
_BUTTON_INPUT_TYPES = {"submit", "button", "reset"}
_HEADING_TAGS = {f"h{i}": i for i in range(1, 7)}
_HEX_RE = re.compile(r"^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_RGB_RE = re.compile(
    r"rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})(?:\s*,\s*(\d+(?:\.\d+)?|\.\d+))?\s*\)"
)
_STYLE_BLOCK_RE = re.compile(r"([^{}]+)\{([^{}]+)\}", re.DOTALL)
_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_FONT_SIZE_RE = re.compile(r"^(\d+(?:\.\d+)?|\.\d+)\s*(px|pt|rem|em)$", re.IGNORECASE)


@dataclass
class Finding:
    """A deterministically confirmed accessibility issue tied to an HTML element."""

    id: str
    rule_id: str
    severity: str  # critical | high | medium | low
    title: str
    message: str
    element_tag: str
    element_snippet: str
    wcag_hint: str


@dataclass
class AISuggestion:
    """An optional LLM-generated explanation and suggested code improvement."""

    finding_id: str
    explanation: str
    suggested_fix: str
    confidence_note: str = "AI-generated suggestion — review before applying."


@dataclass
class AuditReport:
    """Complete audit result keeping confirmed findings strictly separate from AI output."""

    source_name: str
    summary: dict[str, Any]
    confirmed_findings: list[Finding]
    ai_suggestions: list[AISuggestion] = field(default_factory=list)
    ai_status: str = "not_requested"
    notes: list[str] = field(default_factory=list)
    unsupported_checks: list[str] = field(default_factory=lambda: list(UNSUPPORTED_CHECKS))
    disclaimer: str = DISCLAIMER

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_name": self.source_name,
            "summary": self.summary,
            "confirmed_findings": [asdict(f) for f in self.confirmed_findings],
            "ai_suggestions": [asdict(s) for s in self.ai_suggestions],
            "ai_status": self.ai_status,
            "notes": self.notes,
            "unsupported_checks": self.unsupported_checks,
            "disclaimer": self.disclaimer,
        }


def _truncate_snippet(element: Tag, max_len: int = 180) -> str:
    """Build a bounded element snippet without serializing deep subtrees."""
    attrs: list[str] = []
    for key, val in element.attrs.items():
        if isinstance(val, list):
            rendered_val = " ".join(str(item) for item in val)
        elif val is True or val is None:
            attrs.append(str(key))
            continue
        else:
            rendered_val = str(val)
        attrs.append(f'{key}="{rendered_val}"')
    open_tag = f"<{element.name}{' ' + ' '.join(attrs) if attrs else ''}>"
    if element.name in {"img", "input", "br", "hr", "meta", "link"}:
        snippet = open_tag
    else:
        direct_text = " ".join(
            str(node) for node in element.find_all(string=True, recursive=False)
        ).strip()
        if direct_text:
            snippet = f"{open_tag}{direct_text}</{element.name}>"
        else:
            snippet = f"{open_tag}...</{element.name}>" if element.contents else f"{open_tag}</{element.name}>"
    raw = " ".join(snippet.split())
    if len(raw) <= max_len:
        return raw
    return raw[: max_len - 3] + "..."


def _parse_color(value: str | None) -> tuple[int, int, int] | None:
    if not value:
        return None
    token = value.strip().lower().replace("!important", "").strip()
    if token in NAMED_COLORS:
        return NAMED_COLORS[token]
    m = _HEX_RE.match(token)
    if m:
        h = m.group(1)
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    m = _RGB_RE.fullmatch(token)
    if m:
        r, g, b = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            alpha = float(m.group(4)) if m.group(4) is not None else 1.0
        except ValueError:
            return None
        if alpha < 1.0:
            # Translucent color requires compositing against parent background (unsupported).
            return None
        if all(0 <= c <= 255 for c in (r, g, b)):
            return (r, g, b)
    return None


def _relative_luminance(rgb: tuple[int, int, int]) -> float:
    def channel(c: int) -> float:
        s = c / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast_ratio(fg: tuple[int, int, int], bg: tuple[int, int, int]) -> float:
    """Calculate WCAG 2.1 contrast ratio between two opaque RGB colors."""
    l1 = _relative_luminance(fg)
    l2 = _relative_luminance(bg)
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def _parse_declarations(block: str) -> dict[str, str]:
    decls: dict[str, str] = {}
    for item in block.split(";"):
        if ":" not in item:
            continue
        prop, val = item.split(":", 1)
        prop = prop.strip().lower()
        val = val.strip()
        if prop and val:
            decls[prop] = val
    return decls


def _extract_style_rules(soup: BeautifulSoup) -> dict[str, dict[str, str]]:
    """Extract simple element, .class, and #id rules from embedded <style> blocks."""
    rules: dict[str, dict[str, str]] = defaultdict(dict)
    for style_tag in soup.find_all("style"):
        css = _COMMENT_RE.sub("", style_tag.get_text() or "")
        for selector_group, body in _STYLE_BLOCK_RE.findall(css):
            if selector_group.strip().startswith("@"):
                continue
            decls = _parse_declarations(body)
            for raw_sel in selector_group.split(","):
                sel = raw_sel.strip().lower()
                if re.fullmatch(r"[#.]?[a-z0-9_-]+", sel):
                    rules[sel].update(decls)
    return rules


def _effective_inline_styles(tag: Tag, rules: dict[str, dict[str, str]]) -> dict[str, str]:
    merged: dict[str, str] = {}
    tag_name = tag.name.lower()
    if tag_name in rules:
        merged.update(rules[tag_name])
    classes = tag.get("class") or []
    if isinstance(classes, str):
        classes = classes.split()
    for cls in classes:
        key = f".{cls.lower()}"
        if key in rules:
            merged.update(rules[key])
    el_id = tag.get("id")
    if isinstance(el_id, str) and el_id.strip():
        key = f"#{el_id.strip().lower()}"
        if key in rules:
            merged.update(rules[key])
    inline = tag.get("style")
    if isinstance(inline, str) and inline.strip():
        merged.update(_parse_declarations(inline))
    return merged


def _extract_background_color(styles: dict[str, str]) -> tuple[int, int, int] | None:
    if "background-color" in styles:
        return _parse_color(styles["background-color"])
    bg = styles.get("background")
    if bg and "gradient" not in bg.lower() and "url(" not in bg.lower():
        # Match rgb()/rgba() intact before splitting whitespace-delimited shorthand tokens.
        for fn_match in _RGB_RE.finditer(bg):
            parsed = _parse_color(fn_match.group(0))
            if parsed is not None:
                return parsed
        cleaned = _RGB_RE.sub(" ", bg)
        for token in cleaned.split():
            parsed = _parse_color(token)
            if parsed is not None:
                return parsed
    return None


def _is_large_text(styles: dict[str, str]) -> bool:
    size_raw = styles.get("font-size", "").strip()
    if not size_raw:
        return False
    m = _FONT_SIZE_RE.fullmatch(size_raw)
    if not m:
        return False
    try:
        val = float(m.group(1))
    except ValueError:
        return False
    unit = m.group(2).lower()
    if unit == "pt":
        px = val * (96.0 / 72.0)
    elif unit in {"rem", "em"}:
        px = val * 16.0
    else:
        px = val
    weight = styles.get("font-weight", "").strip().lower()
    is_bold = weight in {"bold", "bolder"} or (weight.isdigit() and int(weight) >= 700)
    return px >= 24.0 or (is_bold and px >= 18.66)


def _visible_text(element: Tag) -> str:
    """Collect text excluding descendants hidden via aria-hidden='true' or hidden attr."""
    parts: list[str] = []
    for child in element.children:
        if isinstance(child, Tag):
            if child.get("aria-hidden") == "true" or child.has_attr("hidden"):
                continue
            nested = _visible_text(child)
            if nested:
                parts.append(nested)
        else:
            chunk = str(child).strip()
            if chunk:
                parts.append(chunk)
    return " ".join(parts).strip()


def _resolve_labelledby_text(tag: Tag, id_map: dict[str, list[Tag]]) -> str:
    labelled_by = tag.get("aria-labelledby")
    if not isinstance(labelled_by, str) or not labelled_by.strip():
        return ""
    parts: list[str] = []
    for ref_id in labelled_by.split():
        targets = id_map.get(ref_id) or []
        if targets:
            txt = targets[0].get_text(" ", strip=True)
            if txt:
                parts.append(txt)
    return " ".join(parts).strip()


def _accessible_name(tag: Tag, soup: BeautifulSoup, id_map: dict[str, list[Tag]]) -> str:
    aria_label = (tag.get("aria-label") or "").strip() if isinstance(tag.get("aria-label"), str) else ""
    if aria_label:
        return aria_label
    ref_text = _resolve_labelledby_text(tag, id_map)
    if ref_text:
        return ref_text
    text = _visible_text(tag)
    if text:
        return text
    for img in tag.find_all("img"):
        if img.get("aria-hidden") == "true" or img.has_attr("hidden"):
            continue
        alt = img.get("alt")
        if isinstance(alt, str) and alt.strip():
            return alt.strip()
    for svg in tag.find_all("svg"):
        if svg.get("aria-hidden") == "true" or svg.has_attr("hidden"):
            continue
        if svg.get("aria-label") and str(svg.get("aria-label")).strip():
            return str(svg.get("aria-label")).strip()
        title_el = svg.find("title")
        if title_el and title_el.get_text(strip=True):
            return title_el.get_text(strip=True)
    title = tag.get("title")
    if isinstance(title, str) and title.strip():
        return title.strip()
    return ""


def _has_associated_label(control: Tag, id_map: dict[str, list[Tag]], labeled_for_map: dict[str, str]) -> bool:
    if isinstance(control.get("aria-label"), str) and control["aria-label"].strip():
        return True
    if _resolve_labelledby_text(control, id_map):
        return True
    el_id = control.get("id")
    if isinstance(el_id, str) and el_id.strip():
        if labeled_for_map.get(el_id.strip(), "").strip():
            return True
    parent_label = control.find_parent("label")
    if isinstance(parent_label, Tag) and _visible_text(parent_label):
        return True
    if isinstance(control.get("title"), str) and control["title"].strip():
        return True
    return False


def audit_html(html: str, source_name: str = "input.html") -> AuditReport:
    """Run deterministic static accessibility checks against an HTML string."""
    if not isinstance(html, str) or not html.strip():
        raise ValueError("HTML input must be a non-empty string.")
    encoded_size = len(html.encode("utf-8"))
    if encoded_size > MAX_HTML_BYTES:
        raise ValueError(f"HTML input exceeds maximum allowed size of {MAX_HTML_BYTES} bytes.")

    soup = BeautifulSoup(html, "html.parser")
    findings: list[Finding] = []
    notes: list[str] = []
    counter = 0

    def add(
        rule_id: str,
        severity: str,
        title: str,
        message: str,
        element: Tag,
        wcag_hint: str,
    ) -> None:
        nonlocal counter
        counter += 1
        findings.append(
            Finding(
                id=f"A11Y-{counter:03d}",
                rule_id=rule_id,
                severity=severity,
                title=title,
                message=message,
                element_tag=element.name,
                element_snippet=_truncate_snippet(element),
                wcag_hint=wcag_hint,
            )
        )

    # Collect IDs once for duplicate checks and label/aria-labelledby resolution.
    id_map: dict[str, list[Tag]] = defaultdict(list)
    for tag in soup.find_all(True):
        el_id = tag.get("id")
        if isinstance(el_id, str) and el_id.strip():
            id_map[el_id.strip()].append(tag)

    # 1. Document language (<html>)
    html_tag = soup.find("html")
    if isinstance(html_tag, Tag):
        lang = html_tag.get("lang")
        if not isinstance(lang, str) or not lang.strip():
            add(
                rule_id="missing-document-lang",
                severity="high",
                title="Missing document language",
                message="The <html> element has no non-empty lang attribute.",
                element=html_tag,
                wcag_hint="WCAG 3.1.1 (Language of Page)",
            )
    else:
        notes.append(
            "Input appears to be an HTML fragment without an <html> element; "
            "document language (lang) check was skipped."
        )

    # 2. Duplicate element IDs
    for el_id, elements in id_map.items():
        if len(elements) > 1:
            for dup in elements[1:]:
                add(
                    rule_id="duplicate-id",
                    severity="high",
                    title="Duplicate element ID",
                    message=(
                        f"ID '{el_id}' appears {len(elements)} times in the document; "
                        "IDs must be unique."
                    ),
                    element=dup,
                    wcag_hint="WCAG 4.1.1 (Parsing / Unique IDs)",
                )

    # 3. Missing image alternative text
    for img in soup.find_all("img"):
        role = (img.get("role") or "").strip().lower() if isinstance(img.get("role"), str) else ""
        if role == "presentation" or img.get("aria-hidden") == "true":
            continue
        if not img.has_attr("alt"):
            add(
                rule_id="missing-img-alt",
                severity="high",
                title="Image missing alt attribute",
                message=(
                    "The <img> element is missing an alt attribute. Provide concise "
                    "alternative text, or alt=\"\" if the image is purely decorative."
                ),
                element=img,
                wcag_hint="WCAG 1.1.1 (Non-text Content)",
            )
        else:
            alt_val = img.get("alt")
            if isinstance(alt_val, str) and alt_val != "" and not alt_val.strip():
                add(
                    rule_id="blank-img-alt",
                    severity="medium",
                    title="Image has whitespace-only alt attribute",
                    message="Use meaningful alternative text or an empty alt=\"\" for decorative images.",
                    element=img,
                    wcag_hint="WCAG 1.1.1 (Non-text Content)",
                )

    # 4. Missing form labels
    labeled_for_map: dict[str, str] = {}
    for lbl in soup.find_all("label"):
        for_attr = lbl.get("for")
        if isinstance(for_attr, str) and for_attr.strip():
            key = for_attr.strip()
            txt = _visible_text(lbl)
            if txt:
                labeled_for_map[key] = txt
    for control in soup.find_all(_FORM_TAGS):
        if control.name == "input":
            input_type = str(control.get("type") or "text").strip().lower()
            if input_type in _EXEMPT_INPUT_TYPES:
                continue
        if not _has_associated_label(control, id_map, labeled_for_map):
            add(
                rule_id="missing-form-label",
                severity="high",
                title="Form control missing accessible label",
                message=(
                    f"The <{control.name}> control has no associated <label>, "
                    "aria-label, aria-labelledby, or title attribute."
                ),
                element=control,
                wcag_hint="WCAG 1.3.1 / 3.3.2 / 4.1.2",
            )

    # 5. Heading hierarchy
    prev_level: int | None = None
    h1_elements: list[Tag] = []
    for heading in soup.find_all(list(_HEADING_TAGS.keys())):
        level = _HEADING_TAGS[heading.name]
        if level == 1:
            h1_elements.append(heading)
        if not _accessible_name(heading, soup, id_map):
            add(
                rule_id="empty-heading",
                severity="high",
                title="Empty heading element",
                message=f"The <{heading.name}> element has no visible or accessible text.",
                element=heading,
                wcag_hint="WCAG 1.3.1 / 2.4.6",
            )
        if prev_level is not None and level > prev_level + 1:
            add(
                rule_id="skipped-heading-level",
                severity="medium",
                title="Skipped heading level",
                message=(
                    f"Heading jumps from <h{prev_level}> to <h{level}>. "
                    "Maintain sequential heading order without skipping levels."
                ),
                element=heading,
                wcag_hint="WCAG 1.3.1 (Info and Relationships)",
            )
        prev_level = level

    if len(h1_elements) > 1:
        for extra_h1 in h1_elements[1:]:
            add(
                rule_id="multiple-h1",
                severity="low",
                title="Multiple <h1> headings",
                message=(
                    f"Found {len(h1_elements)} <h1> elements; consider using a single "
                    "top-level <h1> per document for clearer structure."
                ),
                element=extra_h1,
                wcag_hint="WCAG 1.3.1 / 2.4.6 (Best Practice)",
            )

    # 6. Empty buttons and links
    for btn in soup.find_all("button"):
        if btn.has_attr("hidden") or btn.get("aria-hidden") == "true":
            continue
        if not _accessible_name(btn, soup, id_map):
            add(
                rule_id="empty-button",
                severity="critical",
                title="Empty button",
                message=(
                    "The <button> element has no text content, aria-label, "
                    "aria-labelledby, title, or labelled image."
                ),
                element=btn,
                wcag_hint="WCAG 4.1.2 (Name, Role, Value)",
            )
    for inp in soup.find_all("input"):
        if inp.has_attr("hidden") or inp.get("aria-hidden") == "true":
            continue
        input_type = str(inp.get("type") or "").strip().lower()
        if input_type in _BUTTON_INPUT_TYPES:
            has_explicit_value = inp.has_attr("value")
            val = inp.get("value")
            has_val = isinstance(val, str) and bool(val.strip())
            has_default_name = input_type in {"submit", "reset"} and not has_explicit_value
            has_aria = (
                (isinstance(inp.get("aria-label"), str) and bool(inp["aria-label"].strip()))
                or bool(_resolve_labelledby_text(inp, id_map))
                or (isinstance(inp.get("title"), str) and bool(inp["title"].strip()))
            )
            if not has_val and not has_default_name and not has_aria:
                add(
                    rule_id="empty-button",
                    severity="critical",
                    title="Empty input button",
                    message=f"The <input type=\"{input_type}\"> button has no value or accessible label.",
                    element=inp,
                    wcag_hint="WCAG 4.1.2 (Name, Role, Value)",
                )
    for link in soup.find_all("a"):
        if not link.has_attr("href"):
            continue
        if link.has_attr("hidden") or link.get("aria-hidden") == "true":
            continue
        if not _accessible_name(link, soup, id_map):
            add(
                rule_id="empty-link",
                severity="critical",
                title="Empty link",
                message=(
                    "The <a> element has no accessible text, aria-label, "
                    "aria-labelledby, title, or labelled image."
                ),
                element=link,
                wcag_hint="WCAG 2.4.4 (Link Purpose) / 4.1.2",
            )

    # 7. Basic color contrast where foreground and background are both declared
    style_rules = _extract_style_rules(soup)
    for tag in soup.find_all(True):
        if tag.name in {"script", "style", "meta", "link", "head", "title"}:
            continue
        direct_text = "".join(str(s) for s in tag.find_all(string=True, recursive=False)).strip()
        if not direct_text:
            continue
        styles = _effective_inline_styles(tag, style_rules)
        fg = _parse_color(styles.get("color"))
        bg = _extract_background_color(styles)
        if fg is None or bg is None:
            continue
        ratio = contrast_ratio(fg, bg)
        large = _is_large_text(styles)
        threshold = 3.0 if large else 4.5
        if ratio < threshold:
            severity = "high" if ratio < 3.0 else "medium"
            add(
                rule_id="low-color-contrast",
                severity=severity,
                title="Insufficient color contrast",
                message=(
                    f"Contrast ratio is {ratio:.2f}:1 (minimum recommended is "
                    f"{threshold:.1f}:1 for {'large' if large else 'normal'} text)."
                ),
                element=tag,
                wcag_hint="WCAG 1.4.3 (Contrast Minimum)",
            )

    findings.sort(key=lambda f: (SEVERITY_ORDER.get(f.severity, 99), f.id))
    by_severity: dict[str, int] = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    by_rule: dict[str, int] = defaultdict(int)
    for f in findings:
        by_severity[f.severity] = by_severity.get(f.severity, 0) + 1
        by_rule[f.rule_id] += 1

    summary = {
        "total_confirmed_findings": len(findings),
        "by_severity": by_severity,
        "by_rule": dict(sorted(by_rule.items())),
        "html_bytes": encoded_size,
    }
    return AuditReport(
        source_name=source_name,
        summary=summary,
        confirmed_findings=findings,
        notes=notes,
    )


def render_json_report(report: AuditReport) -> str:
    """Serialize an AuditReport to formatted JSON."""
    return json.dumps(report.to_dict(), indent=2)


def render_markdown_report(report: AuditReport) -> str:
    """Render an AuditReport as readable Markdown separating confirmed issues and AI advice."""
    lines = [
        f"# Accessibility Audit Report: `{report.source_name}`",
        "",
        f"> **Disclaimer:** {report.disclaimer}",
        "",
        "## Summary",
        "",
        f"- **Total confirmed findings:** {report.summary['total_confirmed_findings']}",
        f"- **Critical:** {report.summary['by_severity'].get('critical', 0)} | "
        f"**High:** {report.summary['by_severity'].get('high', 0)} | "
        f"**Medium:** {report.summary['by_severity'].get('medium', 0)} | "
        f"**Low:** {report.summary['by_severity'].get('low', 0)}",
        f"- **AI suggestions status:** `{report.ai_status}`",
        "",
    ]

    if report.notes:
        lines.extend(["## Notes", ""])
        for note in report.notes:
            lines.append(f"- {note}")
        lines.append("")

    lines.extend(["## Confirmed Findings (Deterministic)", ""])
    if not report.confirmed_findings:
        lines.append("No issues were detected by the supported static checks.")
        lines.append("")
    else:
        for f in report.confirmed_findings:
            lines.extend(
                [
                    f"### {f.id} — {f.title} (`{f.severity.upper()}`)",
                    f"- **Rule:** `{f.rule_id}` ({f.wcag_hint})",
                    f"- **Element:** `<{f.element_tag}>`",
                    f"- **Issue:** {f.message}",
                    "- **Snippet:**",
                    "```html",
                    f.element_snippet,
                    "```",
                    "",
                ]
            )

    lines.extend(["## AI Suggestions (Advisory — Separate from Confirmed Findings)", ""])
    if not report.ai_suggestions:
        lines.append(f"No AI suggestions included (`{report.ai_status}`).")
        lines.append("")
    else:
        for s in report.ai_suggestions:
            lines.extend(
                [
                    f"### Suggestion for {s.finding_id}",
                    f"- **Explanation:** {s.explanation}",
                    f"- **Note:** {s.confidence_note}",
                    "- **Suggested fix:**",
                    "```html",
                    s.suggested_fix,
                    "```",
                    "",
                ]
            )

    lines.extend(["## Unsupported / Out-of-Scope Checks", ""])
    for item in report.unsupported_checks:
        lines.append(f"- {item}")
    lines.append("")
    return "\n".join(lines)
