"""Offline unit tests for the AI Web Accessibility Audit Agent."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from app import run_cli
from auditor import (
    DISCLAIMER,
    UNSUPPORTED_CHECKS,
    audit_html,
    contrast_ratio,
    render_json_report,
    render_markdown_report,
)
from llm_advisor import generate_ai_suggestions

EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "examples"


class AccessibilityAuditorTests(unittest.TestCase):
    def test_synthetic_accessible_example_has_zero_findings(self) -> None:
        html = (EXAMPLES_DIR / "accessible.html").read_text(encoding="utf-8")
        report = audit_html(html, source_name="accessible.html")
        self.assertEqual(report.summary["total_confirmed_findings"], 0)
        self.assertEqual(report.confirmed_findings, [])
        self.assertEqual(report.disclaimer, DISCLAIMER)
        self.assertTrue(len(report.unsupported_checks) >= len(UNSUPPORTED_CHECKS))

    def test_synthetic_inaccessible_example_detects_all_required_categories(self) -> None:
        html = (EXAMPLES_DIR / "inaccessible.html").read_text(encoding="utf-8")
        report = audit_html(html, source_name="inaccessible.html")
        rule_ids = {f.rule_id for f in report.confirmed_findings}

        expected_rules = {
            "missing-document-lang",
            "missing-img-alt",
            "missing-form-label",
            "skipped-heading-level",
            "empty-button",
            "empty-link",
            "duplicate-id",
            "low-color-contrast",
        }
        self.assertTrue(expected_rules.issubset(rule_ids), f"Missing rules: {expected_rules - rule_ids}")

        # Every confirmed finding must reference an actual HTML tag and snippet.
        for finding in report.confirmed_findings:
            self.assertTrue(finding.element_tag)
            self.assertTrue(finding.element_snippet.startswith("<"))
            self.assertIn(finding.severity, {"critical", "high", "medium", "low"})

    def test_decorative_and_labeled_controls_are_not_flagged(self) -> None:
        html = """
        <html lang="en">
          <body>
            <h1>Docs</h1>
            <img src="spacer.png" alt="">
            <img src="icon.png" role="presentation">
            <label>Search <input type="search" name="q"></label>
            <input type="text" aria-label="Filter results">
            <input type="hidden" name="csrf" value="abc">
            <input type="submit" value="Go">
            <button aria-label="Close modal"></button>
            <a href="/home"><img src="logo.png" alt="Home"></a>
          </body>
        </html>
        """
        report = audit_html(html)
        self.assertEqual(report.confirmed_findings, [])

    def test_heading_hierarchy_empty_and_multiple_h1(self) -> None:
        html = """
        <html lang="en">
          <body>
            <h1>First</h1>
            <h4>Jump</h4>
            <h1>Second</h1>
            <h2>   </h2>
          </body>
        </html>
        """
        report = audit_html(html)
        rules = [f.rule_id for f in report.confirmed_findings]
        self.assertIn("skipped-heading-level", rules)
        self.assertIn("multiple-h1", rules)
        self.assertIn("empty-heading", rules)

    def test_contrast_ratio_calculation_and_large_text_threshold(self) -> None:
        self.assertAlmostEqual(contrast_ratio((0, 0, 0), (255, 255, 255)), 21.0, places=2)
        self.assertAlmostEqual(contrast_ratio((128, 128, 128), (128, 128, 128)), 1.0, places=2)

        # #767676 on #ffffff is ~4.54:1 (passes normal text)
        # #949494 on #ffffff is ~3.03:1 (passes large text >=24px, fails normal text)
        html = """
        <html lang="en">
          <body>
            <p style="color: #767676; background-color: #ffffff;">Pass normal</p>
            <p style="color: #949494; background-color: #ffffff; font-size: 24px;">Pass large</p>
            <p style="color: #949494; background-color: #ffffff; font-size: 14px;">Fail normal</p>
          </body>
        </html>
        """
        report = audit_html(html)
        contrast_findings = [f for f in report.confirmed_findings if f.rule_id == "low-color-contrast"]
        self.assertEqual(len(contrast_findings), 1)
        self.assertIn("Fail normal", contrast_findings[0].element_snippet)

    def test_fragment_without_html_element_notes_skipped_lang_check(self) -> None:
        report = audit_html('<div><img src="photo.png"></div>', source_name="fragment.html")
        rule_ids = {f.rule_id for f in report.confirmed_findings}
        self.assertEqual(rule_ids, {"missing-img-alt"})
        self.assertTrue(any("lang" in note.lower() for note in report.notes))

    def test_untrusted_script_is_never_executed(self) -> None:
        marker = EXAMPLES_DIR / "_should_not_exist.txt"
        html = f"""
        <html lang="en">
          <body>
            <script>import os; open({str(marker)!r}, 'w').write('pwned')</script>
            <p>Static parse only.</p>
          </body>
        </html>
        """
        audit_html(html)
        self.assertFalse(marker.exists())

    def test_rejects_empty_html_input(self) -> None:
        with self.assertRaises(ValueError):
            audit_html("   \n  ")

    def test_llm_suggestions_are_separate_and_ignore_unknown_finding_ids(self) -> None:
        report = audit_html('<html lang="en"><body><img src="logo.png"></body></html>')
        self.assertEqual(len(report.confirmed_findings), 1)
        fid = report.confirmed_findings[0].id

        def fake_transport(url, headers, payload):
            self.assertTrue(url.endswith("/chat/completions"))
            self.assertIn("Bearer", headers["Authorization"])
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "suggestions": [
                                        {
                                            "finding_id": fid,
                                            "explanation": "Screen readers cannot describe the image.",
                                            "suggested_fix": '<img src="logo.png" alt="Company logo">',
                                        },
                                        {
                                            "finding_id": "A11Y-999",
                                            "explanation": "Hallucinated ID must be ignored.",
                                            "suggested_fix": "<div>ignored</div>",
                                        },
                                    ]
                                }
                            )
                        }
                    }
                ]
            }

        enriched = generate_ai_suggestions(
            report,
            api_key="test-key",
            model="mock-model",
            transport=fake_transport,
        )
        self.assertEqual(len(enriched.confirmed_findings), 1)
        self.assertEqual(len(enriched.ai_suggestions), 1)
        self.assertEqual(enriched.ai_suggestions[0].finding_id, fid)
        self.assertIn("ok (mock-model)", enriched.ai_status)

    def test_llm_handles_missing_key_and_bad_json_gracefully(self) -> None:
        report = audit_html('<html lang="en"><body><button></button></body></html>')
        no_key = generate_ai_suggestions(report, api_key="")
        self.assertEqual(no_key.ai_suggestions, [])
        self.assertIn("unavailable", no_key.ai_status)

        bad_json = generate_ai_suggestions(
            report,
            api_key="test-key",
            transport=lambda u, h, p: {"choices": [{"message": {"content": "not json"}}]},
        )
        self.assertEqual(bad_json.ai_suggestions, [])
        self.assertIn("unavailable", bad_json.ai_status)
        # Confirmed findings remain intact.
        self.assertEqual(len(bad_json.confirmed_findings), 1)

    def test_markdown_and_json_reports_and_cli_export(self) -> None:
        html = (EXAMPLES_DIR / "inaccessible.html").read_text(encoding="utf-8")
        report = audit_html(html, source_name="inaccessible.html")
        md = render_markdown_report(report)
        self.assertIn("## Confirmed Findings (Deterministic)", md)
        self.assertIn("## AI Suggestions (Advisory — Separate from Confirmed Findings)", md)
        self.assertIn("## Unsupported / Out-of-Scope Checks", md)
        self.assertIn("does NOT guarantee WCAG conformance", md)

        parsed = json.loads(render_json_report(report))
        self.assertEqual(parsed["source_name"], "inaccessible.html")
        self.assertEqual(parsed["summary"]["total_confirmed_findings"], len(report.confirmed_findings))

        out_path = EXAMPLES_DIR / "_tmp_test_report.json"
        try:
            code = run_cli(["--file", str(EXAMPLES_DIR / "accessible.html"), "--format", "json", "--output", str(out_path)])
            self.assertEqual(code, 0)
            cli_data = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(cli_data["summary"]["total_confirmed_findings"], 0)
        finally:
            if out_path.exists():
                out_path.unlink()

    def test_empty_label_and_labelledby_targets_are_still_flagged(self) -> None:
        html = """
        <html lang="en">
          <body>
            <span id="empty-lbl">   </span>
            <label for="f1">   </label>
            <input id="f1" type="text">
            <input id="f2" type="text" aria-labelledby="empty-lbl">
            <input id="f3" type="text" aria-labelledby="missing-id">
            <input type="button" aria-labelledby="empty-lbl">
            <label><input type="checkbox"></label>
          </body>
        </html>
        """
        report = audit_html(html)
        rules = [f.rule_id for f in report.confirmed_findings]
        self.assertEqual(rules.count("missing-form-label"), 4)
        self.assertEqual(rules.count("empty-button"), 1)

    def test_malformed_css_percentage_font_and_spaced_rgb_background(self) -> None:
        html = """
        <html lang="en">
          <body>
            <p style="color: rgba(0, 0, 0, ..); background: #fff;">Malformed alpha</p>
            <p style="color: #949494; background: rgb(255, 255, 255); font-size: ..px;">Malformed size</p>
            <p style="color: #949494; background: rgb(255, 255, 255); font-size: 50%;">Percent size</p>
          </body>
        </html>
        """
        report = audit_html(html)
        contrast_findings = [f for f in report.confirmed_findings if f.rule_id == "low-color-contrast"]
        # Both #949494 on rgb(255, 255, 255) paragraphs fail normal-text 4.5:1 threshold.
        self.assertEqual(len(contrast_findings), 2)

    def test_hidden_buttons_default_submit_placeholder_anchor_and_aria_hidden_text(self) -> None:
        html = """
        <html lang="en">
          <body>
            <button hidden></button>
            <button aria-hidden="true"></button>
            <input type="submit">
            <input type="reset">
            <a id="section-anchor"></a>
            <button><span aria-hidden="true">Icon</span></button>
            <input type="submit" value="">
            <input type="button">
          </body>
        </html>
        """
        report = audit_html(html)
        rules = [f.rule_id for f in report.confirmed_findings]
        self.assertEqual(rules.count("empty-button"), 3)
        self.assertNotIn("empty-link", rules)

    def test_llm_handles_non_dict_response_and_timeout_gracefully(self) -> None:
        report = audit_html('<html lang="en"><body><button></button></body></html>')

        list_resp = generate_ai_suggestions(
            report,
            api_key="test-key",
            transport=lambda u, h, p: [],  # type: ignore[arg-type,return-value]
        )
        self.assertEqual(list_resp.ai_suggestions, [])
        self.assertIn("unavailable", list_resp.ai_status)
        self.assertEqual(len(list_resp.confirmed_findings), 1)

        def timeout_transport(u, h, p):
            raise TimeoutError("read timed out")

        timeout_resp = generate_ai_suggestions(
            report,
            api_key="test-key",
            transport=timeout_transport,
        )
        self.assertEqual(timeout_resp.ai_suggestions, [])
        self.assertIn("unavailable", timeout_resp.ai_status)
        self.assertEqual(len(timeout_resp.confirmed_findings), 1)

    def test_snippet_does_not_serialize_deep_subtrees(self) -> None:
        nested_open = "".join('<div id="dup">' for _ in range(120))
        nested_close = "</div>" * 120
        html = f'<html lang="en"><body>{nested_open}leaf{nested_close}</body></html>'
        report = audit_html(html)
        dup_findings = [f for f in report.confirmed_findings if f.rule_id == "duplicate-id"]
        self.assertEqual(len(dup_findings), 119)
        self.assertTrue(all(len(f.element_snippet) <= 180 for f in dup_findings))


if __name__ == "__main__":
    unittest.main()
