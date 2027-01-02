import logging
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import redactor


class RedactorTests(unittest.TestCase):
    def test_issue_example_redaction(self):
        text = "Contact Rahul at rahul@example.com for project updates."
        with patch.object(redactor, "_load_spacy_model", return_value=None):
            detections = redactor.detect_pii(text)
        output = redactor.redact_text(text, detections)
        self.assertEqual(output, "Contact [PERSON] at [EMAIL] for project updates.")

    def test_detects_all_supported_categories(self):
        text = (
            "Contact Ms. Priya Sharma at priya.sharma@example.org or +1 (555) 234-5678. "
            "Host 192.168.10.24 and 2001:0db8:85a3:0000:0000:8a2e:0370:7334. "
            "SSN 123-45-6789, PAN ABCDE1234F, Aadhaar 1234 5678 9012."
        )
        with patch.object(redactor, "_load_spacy_model", return_value=None):
            detections = redactor.detect_pii(text)

        categories = {d.category for d in detections}
        self.assertEqual(
            categories,
            {"PERSON", "EMAIL", "PHONE", "IP_ADDRESS", "ID_NUMBER"},
        )
        output = redactor.redact_text(text, detections)
        self.assertNotIn("priya.sharma@example.org", output)
        self.assertNotIn("555", output)
        self.assertNotIn("192.168.10.24", output)
        self.assertNotIn("2001:0db8:85a3:0000:0000:8a2e:0370:7334", output)
        self.assertNotIn("123-45-6789", output)
        self.assertNotIn("ABCDE1234F", output)
        self.assertNotIn("1234 5678 9012", output)
        self.assertNotIn("Priya Sharma", output)

    def test_category_filtering(self):
        text = "Contact Rahul at rahul@example.com or 555-234-5678."
        with patch.object(redactor, "_load_spacy_model", return_value=None):
            detections = redactor.detect_pii(text, categories=["EMAIL"])
        output = redactor.redact_text(text, detections)
        self.assertEqual(output, "Contact Rahul at [EMAIL] or 555-234-5678.")

    def test_review_and_correction_disables_or_relabels_detection(self):
        text = "Contact Rahul at rahul@example.com for project updates."
        with patch.object(redactor, "_load_spacy_model", return_value=None):
            detections = redactor.detect_pii(text)

        detections[0].enabled = False
        detections[1].label = "[CONTACT_EMAIL]"
        output = redactor.redact_text(text, detections)
        self.assertEqual(output, "Contact Rahul at [CONTACT_EMAIL] for project updates.")

    def test_uses_local_spacy_ner_when_available(self):
        text = "Alice Johnson submitted the report."
        fake_ent = SimpleNamespace(start_char=0, end_char=13, text="Alice Johnson", label_="PERSON")
        fake_nlp = lambda _t: SimpleNamespace(ents=[fake_ent])

        with patch.object(redactor, "_load_spacy_model", return_value=fake_nlp):
            detections = redactor.detect_pii(text, categories=["PERSON"])

        self.assertEqual(len(detections), 1)
        self.assertEqual(detections[0].text, "Alice Johnson")
        self.assertEqual(detections[0].source, "ner")
        self.assertEqual(redactor.redact_text(text, detections), "[PERSON] submitted the report.")

    def test_highlight_html_escapes_markup_and_marks_detections(self):
        text = "<script>alert(1)</script> rahul@example.com"
        detections = redactor.detect_pii(text, categories=["EMAIL"])
        rendered = redactor.highlight_html(text, detections)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", rendered)
        self.assertIn("<mark", rendered)
        self.assertIn("[EMAIL]", rendered)

    def test_sensitive_data_is_not_logged(self):
        text = "Contact Rahul at rahul@example.com, SSN 123-45-6789."
        with self.assertNoLogs(level=logging.DEBUG):
            with patch.object(redactor, "_load_spacy_model", return_value=None):
                detections = redactor.detect_pii(text)
                redactor.redact_text(text, detections)
                redactor.highlight_html(text, detections)
