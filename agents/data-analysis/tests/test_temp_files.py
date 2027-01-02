"""Offline tests for per-analysis temporary-file ownership and cleanup."""

import tempfile
import unittest
from pathlib import Path

from temp_files import TemporaryFiles


class TemporaryFilesTests(unittest.TestCase):
    def make_file(self, directory, name, content="temporary"):
        path = Path(directory) / name
        path.write_text(content, encoding="utf-8")
        return path

    def test_successful_analysis_cleans_tracked_files_only(self):
        with tempfile.TemporaryDirectory() as directory:
            generated = self.make_file(directory, "chart.png")
            uploaded_dataset = self.make_file(directory, "uploaded.csv", "original data")

            with TemporaryFiles() as temporary_files:
                temporary_files.track(generated)

            self.assertFalse(generated.exists())
            self.assertTrue(uploaded_dataset.exists())
            self.assertEqual(uploaded_dataset.read_text(encoding="utf-8"), "original data")

    def test_visualization_failure_still_cleans_created_files(self):
        with tempfile.TemporaryDirectory() as directory:
            generated = self.make_file(directory, "partial-chart.png")

            with self.assertRaisesRegex(RuntimeError, "visualization failed"):
                with TemporaryFiles() as temporary_files:
                    temporary_files.track(generated)
                    raise RuntimeError("visualization failed")

            self.assertFalse(generated.exists())

    def test_ai_analysis_failure_still_cleans_visualizations(self):
        with tempfile.TemporaryDirectory() as directory:
            generated = self.make_file(directory, "chart.png")

            with self.assertRaisesRegex(RuntimeError, "AI analysis failed"):
                with TemporaryFiles() as temporary_files:
                    temporary_files.track(generated)
                    raise RuntimeError("AI analysis failed")

            self.assertFalse(generated.exists())

    def test_cleanup_is_safe_when_file_was_already_deleted(self):
        with tempfile.TemporaryDirectory() as directory:
            generated = self.make_file(directory, "already-removed.png")
            temporary_files = TemporaryFiles()
            temporary_files.track(generated)
            generated.unlink()

            temporary_files.cleanup()
            temporary_files.cleanup()

            self.assertFalse(generated.exists())

    def test_independent_sessions_only_clean_their_own_files(self):
        with tempfile.TemporaryDirectory() as directory:
            first_file = self.make_file(directory, "session-one.png")
            second_file = self.make_file(directory, "session-two.png")
            first_session = TemporaryFiles()
            second_session = TemporaryFiles()
            first_session.track(first_file)
            second_session.track(second_file)

            first_session.cleanup()

            self.assertFalse(first_file.exists())
            self.assertTrue(second_file.exists())

            second_session.cleanup()
            self.assertFalse(second_file.exists())

    def test_cleanup_failure_is_logged_without_masking_analysis(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as directory:
            generated = self.make_file(directory, "locked.png")
            temporary_files = TemporaryFiles()
            temporary_files.track(generated)

            with patch("temp_files.os.remove", side_effect=PermissionError("locked")):
                with self.assertLogs("temp_files", level="WARNING"):
                    temporary_files.cleanup()

            self.assertTrue(generated.exists())


if __name__ == "__main__":
    unittest.main()
