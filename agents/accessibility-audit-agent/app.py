"""CLI and Streamlit entrypoint for the AI Web Accessibility Audit Agent."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from auditor import (
    AuditReport,
    audit_html,
    render_json_report,
    render_markdown_report,
)
from llm_advisor import generate_ai_suggestions

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass


def _is_streamlit_runtime() -> bool:
    try:
        from streamlit.runtime.scriptrunner import get_script_run_ctx

        return get_script_run_ctx() is not None
    except Exception:
        return False


def _render_streamlit_ui() -> None:
    import streamlit as st

    st.set_page_config(page_title="AI Web Accessibility Audit Agent", layout="wide")
    st.title("AI Web Accessibility Audit Agent")
    st.caption(
        "Static HTML accessibility checks (never executes uploaded HTML or scripts). "
        "Does not guarantee WCAG conformance or legal compliance."
    )

    with st.sidebar:
        st.header("Audit Options")
        use_ai = st.checkbox(
            "Add optional AI explanations & fixes",
            value=False,
            help="Requires LLM_API_KEY configured in your environment or .env file.",
        )
        st.subheader("Unsupported Checks")
        st.write(
            "External CSS cascade, JavaScript-rendered DOM, keyboard focus order, "
            "screen-reader announcements, alt-text quality, gradients/images contrast, "
            "and complex ARIA widgets are out of scope."
        )

    source_mode = st.radio("HTML Input Source", ["Paste HTML", "Upload HTML file"], horizontal=True)
    html_text = ""
    source_name = "pasted.html"

    if source_mode == "Paste HTML":
        html_text = st.text_area(
            "Paste HTML markup",
            height=240,
            placeholder='<html lang="en"><body><h1>Hello</h1></body></html>',
        )
    else:
        uploaded = st.file_uploader("Upload an HTML file (.html / .htm)", type=["html", "htm"])
        if uploaded is not None:
            source_name = uploaded.name
            html_text = uploaded.read().decode("utf-8", errors="replace")

    if st.button("Run Accessibility Audit", type="primary", disabled=not html_text.strip()):
        try:
            report = audit_html(html_text, source_name=source_name)
        except ValueError as exc:
            st.error(str(exc))
            st.session_state.pop("last_audit_report", None)
            return

        if use_ai:
            with st.spinner("Requesting advisory AI suggestions..."):
                report = generate_ai_suggestions(report)

        st.session_state["last_audit_report"] = report

    report = st.session_state.get("last_audit_report")
    if report is not None:
        st.warning(report.disclaimer)

        counts = report.summary["by_severity"]
        c1, c2, c3, c4, c5 = st.columns(5)
        c1.metric("Total Findings", report.summary["total_confirmed_findings"])
        c2.metric("Critical", counts.get("critical", 0))
        c3.metric("High", counts.get("high", 0))
        c4.metric("Medium", counts.get("medium", 0))
        c5.metric("Low", counts.get("low", 0))

        st.subheader("Confirmed Findings (Deterministic)")
        if not report.confirmed_findings:
            st.success("No issues detected by the supported static checks.")
        else:
            for f in report.confirmed_findings:
                with st.expander(f"[{f.severity.upper()}] {f.id}: {f.title} (<{f.element_tag}>)"):
                    st.write(f"**Rule:** `{f.rule_id}` ({f.wcag_hint})")
                    st.write(f.message)
                    st.code(f.element_snippet, language="html")

        st.subheader("AI Suggestions (Advisory — Separate from Confirmed Findings)")
        st.caption(f"AI status: `{report.ai_status}`")
        if report.ai_suggestions:
            for s in report.ai_suggestions:
                with st.expander(f"Suggestion for {s.finding_id}"):
                    st.write(s.explanation)
                    st.caption(s.confidence_note)
                    st.code(s.suggested_fix, language="html")
        else:
            st.info("No AI suggestions generated.")

        if report.notes:
            st.subheader("Audit Notes")
            for note in report.notes:
                st.write(f"- {note}")

        st.subheader("Unsupported / Out-of-Scope Checks")
        for item in report.unsupported_checks:
            st.write(f"- {item}")

        md_report = render_markdown_report(report)
        json_report = render_json_report(report)
        d1, d2 = st.columns(2)
        d1.download_button(
            "Download Markdown Report",
            data=md_report,
            file_name="accessibility-audit-report.md",
            mime="text/markdown",
        )
        d2.download_button(
            "Download JSON Report",
            data=json_report,
            file_name="accessibility-audit-report.json",
            mime="application/json",
        )


def run_cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Static HTML accessibility audit CLI.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--file", type=Path, help="Path to an HTML file to audit.")
    source.add_argument("--stdin", action="store_true", help="Read HTML markup from stdin.")
    parser.add_argument("--format", choices=("md", "json"), default="md", help="Report output format.")
    parser.add_argument("--output", type=Path, help="Optional file path to write the report.")
    parser.add_argument(
        "--with-ai",
        action="store_true",
        help="Optionally request LLM explanations/fixes via configured LLM_API_KEY.",
    )
    args = parser.parse_args(argv)

    if args.file is not None:
        html = args.file.read_text(encoding="utf-8", errors="replace")
        source_name = args.file.name
    else:
        html = sys.stdin.read()
        source_name = "stdin.html"

    report: AuditReport = audit_html(html, source_name=source_name)
    if args.with_ai:
        report = generate_ai_suggestions(report)

    rendered = render_json_report(report) if args.format == "json" else render_markdown_report(report)
    if args.output is not None:
        args.output.write_text(rendered, encoding="utf-8")
        print(f"Wrote audit report to {args.output}")
    else:
        print(rendered)
    return 0


def main() -> int:
    if _is_streamlit_runtime():
        _render_streamlit_ui()
        return 0
    return run_cli()


if __name__ == "__main__":
    raise SystemExit(main())
