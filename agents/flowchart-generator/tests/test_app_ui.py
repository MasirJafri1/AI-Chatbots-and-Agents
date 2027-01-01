"""Rerun behaviour of the Streamlit page, driven by Streamlit's own AppTest.

The rest of the suite is standard-library only. This file is skipped when
Streamlit is not installed, so a bare `python ../../scripts/run_agent_tests.py`
still works offline, and CI (which installs requirements.txt) runs it for real.
"""

import pathlib
import unittest

try:
    from streamlit.testing.v1 import AppTest
except Exception:  # pragma: no cover - Streamlit is the UI dependency only
    AppTest = None

APP = str(pathlib.Path(__file__).resolve().parents[1] / "app.py")
EDITED = (
    "flowchart TD\n"
    "    start([Start])\n"
    '    s1["Only step"]\n'
    "    start --> s1\n"
    "    s1 --> finish\n"
    "    finish([Done])\n"
)


@unittest.skipIf(AppTest is None, "streamlit is not installed")
class EditorRerunTest(unittest.TestCase):
    """The editor keeps what was typed, and a new generation replaces it once."""

    def setUp(self):
        self.at = AppTest.from_file(APP, default_timeout=30)
        self.at.run()
        self.at.button[0].click().run()

    def editor(self):
        return self.at.text_area(key="edited_source")

    def test_generate_fills_the_editor_and_offers_the_download(self):
        self.assertEqual([error.value for error in self.at.exception], [])
        self.assertTrue(self.editor().value.startswith("flowchart TD"))
        self.assertEqual(len(self.at.get("download_button")), 1)

    def test_a_second_edit_is_not_discarded(self):
        self.editor().set_value(EDITED).run()
        self.assertEqual(self.editor().value, EDITED)
        second = EDITED.replace("Only step", "Second edit")
        self.editor().set_value(second).run()
        self.assertEqual(self.editor().value, second)
        self.assertEqual([error.value for error in self.at.exception], [])

    def test_an_invalid_edit_is_reported_and_the_download_is_withdrawn(self):
        self.editor().set_value("not a diagram").run()
        messages = [error.value for error in self.at.error]
        self.assertTrue(any("flowchart" in message for message in messages))
        self.assertEqual(len(self.at.get("download_button")), 0)

    def test_regenerating_replaces_the_editor(self):
        self.editor().set_value("not a diagram").run()
        self.at.button[0].click().run()
        self.assertTrue(self.editor().value.startswith("flowchart TD"))
        self.assertEqual(len(self.at.get("download_button")), 1)


if __name__ == "__main__":
    unittest.main()
