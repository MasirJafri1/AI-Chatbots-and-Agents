"""Offline unit tests for the agents.py environment doctor."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import agents


class DoctorTests(unittest.TestCase):
    def make_agent(self, root):
        path = Path(root) / "sample-agent"
        path.mkdir()
        (path / "agent.json").write_text(json.dumps({
            "name": "Sample", "description": "A sample agent", "entrypoint": "app.py"
        }), encoding="utf-8")
        (path / "app.py").write_text("print('hello')\n", encoding="utf-8")
        (path / "README.md").write_text("# Sample\n", encoding="utf-8")
        (path / "requirements.txt").write_text("", encoding="utf-8")
        (path / ".env.example").write_text(
            "API_KEY=\nexport SECOND_KEY=\n# IGNORED_KEY=\nAPI_KEY=duplicate\n",
            encoding="utf-8",
        )
        return path

    def test_reports_python_and_required_files(self):
        with tempfile.TemporaryDirectory() as root:
            rows = agents.diagnose(self.make_agent(root), environ={}, python_version="3.11.8")
            self.assertIn(("Python version", True, "3.11.8"), rows)
            self.assertIn(("Agent manifest", True, "agent.json"), rows)
            self.assertIn(("Requirements file", True, "requirements.txt"), rows)
            self.assertFalse(next(ok for name, ok, _ in rows if name == "Virtual environment"))

    def test_missing_values_are_not_configured(self):
        self.assertFalse(agents._has_value(None))
        self.assertFalse(agents._has_value(""))
        self.assertFalse(agents._has_value("   "))
        self.assertTrue(agents._has_value(" configured "))

    def test_rejects_plain_directory_as_virtual_environment(self):
        with tempfile.TemporaryDirectory() as root:
            path = self.make_agent(root)
            (path / ".venv").mkdir()
            rows = agents.diagnose(path, environ={})
            self.assertFalse(next(ok for name, ok, _ in rows if name == "Virtual environment"))

    def test_detects_real_dot_venv_and_venv(self):
        with tempfile.TemporaryDirectory() as root:
            path = self.make_agent(root)
            venv = path / ".venv"
            (venv / "bin").mkdir(parents=True)
            (venv / "pyvenv.cfg").write_text("home = /usr/bin\\n", encoding="utf-8")
            (venv / "bin" / "python").touch()
            rows = agents.diagnose(path, environ={})
            self.assertTrue(next(ok for name, ok, _ in rows if name == "Virtual environment"))
            import shutil
            shutil.rmtree(venv)
            venv = path / "venv"
            (venv / "Scripts").mkdir(parents=True)
            (venv / "pyvenv.cfg").write_text("home = C:\\\\Python311\\n", encoding="utf-8")
            (venv / "Scripts" / "python.exe").touch()
            rows = agents.diagnose(path, environ={})
            self.assertTrue(next(ok for name, ok, _ in rows if name == "Virtual environment"))

    def test_environment_variables_are_checked_without_exposing_values(self):
        with tempfile.TemporaryDirectory() as root:
            path = self.make_agent(root)
            secret = "never-print-this-secret"
            rows = agents.diagnose(path, environ={"API_KEY": secret, "SECOND_KEY": ""})
            self.assertTrue(next(ok for name, ok, _ in rows if name == "API_KEY"))
            self.assertFalse(next(ok for name, ok, _ in rows if name == "SECOND_KEY"))
            self.assertEqual([name for name, _, _ in rows].count("API_KEY"), 1)
            self.assertNotIn(secret, repr(rows))

    def test_reads_dotenv_values_but_not_empty_values(self):
        with tempfile.TemporaryDirectory() as root:
            path = self.make_agent(root)
            secret = "local-secret-value"
            (path / ".env").write_text(f"API_KEY='{secret}'\nSECOND_KEY=\n", encoding="utf-8")
            rows = agents.diagnose(path, environ={})
            self.assertTrue(next(ok for name, ok, _ in rows if name == "API_KEY"))
            self.assertFalse(next(ok for name, ok, _ in rows if name == "SECOND_KEY"))
            self.assertNotIn(secret, repr(rows))

    def test_invalid_manifest_is_reported_as_a_failed_check(self):
        with tempfile.TemporaryDirectory() as root:
            path = self.make_agent(root)
            (path / "agent.json").write_text("{invalid", encoding="utf-8")
            rows = agents.diagnose(path, environ={})
            self.assertFalse(next(ok for name, ok, _ in rows if name == "Agent manifest"))
            detail = next(detail for name, _, detail in rows if name == "Agent manifest")
            self.assertEqual(detail, "Invalid or unreadable agent manifest")
            self.assertNotIn("invalid", detail.lower().replace("invalid or unreadable agent manifest", ""))

    def test_missing_environment_example_is_reported_without_crashing(self):
        with tempfile.TemporaryDirectory() as root:
            path = self.make_agent(root)
            (path / ".env.example").unlink()
            rows = agents.diagnose(path, environ={})
            self.assertIn(("Environment example", False, ".env.example"), rows)
            self.assertFalse(any(name == "API_KEY" for name, _, _ in rows))

    def test_doctor_output_never_contains_secret_values(self):
        with tempfile.TemporaryDirectory() as root:
            path = self.make_agent(root)
            secret = "super-sensitive-value"
            with patch.object(agents, "selected", return_value=path), patch.dict(os.environ, {"API_KEY": secret}):
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    result = agents.doctor("sample-agent")
            self.assertEqual(result, 1)
            self.assertIn("API_KEY: Configured", output.getvalue())
            self.assertNotIn(secret, output.getvalue())

    def test_unknown_agent_has_a_friendly_error(self):
        with patch.object(agents, "AGENTS", Path("/nonexistent/agents")):
            with self.assertRaisesRegex(ValueError, "Unknown agent"):
                agents.selected("missing-agent")


if __name__ == "__main__":
    unittest.main()
