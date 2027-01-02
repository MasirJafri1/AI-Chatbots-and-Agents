"""Mocked tests for temporary-file cleanup across the real analysis workflow."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pandas as pd

import app
from temp_files import TemporaryFiles


class AnalysisWorkflowCleanupTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.steps = (
            "step_dataset_summary",
            "step_ai_plan",
            "step_visualizations",
            "step_visual_insights_streaming",
            "step_final_report",
        )
        self.step_patches = [
            patch.object(app, name, new_callable=AsyncMock)
            for name in self.steps
        ]
        for step_patch in self.step_patches:
            step_patch.start()
            self.addCleanup(step_patch.stop)

        # run_analysis() sends a final Chainlit message; keep this test offline
        # and independent of Chainlit's request/session context.
        self.message_patch = patch.object(app.cl, "Message")
        self.message_class = self.message_patch.start()
        self.message_class.return_value.send = AsyncMock()
        self.addCleanup(self.message_patch.stop)

    async def test_partial_visualization_failure_cleans_files_created_before_failure(self):
        df = pd.DataFrame({"value": [1, 2, 3]})
        with tempfile.TemporaryDirectory() as directory:
            created = Path(directory) / "first-chart.png"

            def save_then_fail(fig):
                app.plt.close(fig)
                if created.exists():
                    raise RuntimeError("second visualization failed")
                created.write_bytes(b"chart")
                return str(created)

            with patch.object(app, "save_fig", side_effect=save_then_fail), patch.object(
                app, "ai_text_analysis", new_callable=AsyncMock, return_value="analysis"
            ):
                with TemporaryFiles() as temporary_files:
                    await app.run_analysis(df, temporary_files)
                    self.assertTrue(created.exists())

            self.assertFalse(created.exists())

    async def test_ai_analysis_failure_cleans_visualizations_from_real_generator(self):
        df = pd.DataFrame({"value": [1, 2, 3]})
        with tempfile.TemporaryDirectory() as directory:
            created = Path(directory) / "chart.png"

            def save_chart(fig):
                app.plt.close(fig)
                created.write_bytes(b"chart")
                return str(created)

            analysis = AsyncMock(side_effect=["plan", RuntimeError("AI analysis failed")])
            with patch.object(app, "save_fig", side_effect=save_chart), patch.object(
                app, "ai_text_analysis", analysis
            ):
                with self.assertRaisesRegex(RuntimeError, "AI analysis failed"):
                    with TemporaryFiles() as temporary_files:
                        await app.run_analysis(df, temporary_files)

            self.assertFalse(created.exists())
            analysis.assert_awaited()
            self.assertEqual(analysis.await_count, 2)


if __name__ == "__main__":
    unittest.main()
