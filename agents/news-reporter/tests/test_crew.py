import contextlib
import importlib
import io
import sys
import unittest
from unittest.mock import MagicMock, patch

import crew


class CrewCliTests(unittest.TestCase):
    def test_topic_is_parsed_and_stripped(self):
        args = crew.parse_args(["--topic", "  Renewable energy  "])
        self.assertEqual(args.topic, "Renewable energy")

    def test_missing_or_empty_topic_is_rejected(self):
        for argv in ([], ["--topic"], ["--topic", ""], ["--topic", "   "]):
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as caught:
                    crew.parse_args(argv)
                self.assertEqual(caught.exception.code, 2)

    def test_import_does_not_load_the_agents(self):
        with patch.dict(sys.modules):
            for name in ("crew", "crewai", "agents", "tasks", "tools"):
                sys.modules.pop(name, None)
            importlib.import_module("crew")
            for name in ("crewai", "agents", "tasks", "tools"):
                self.assertNotIn(name, sys.modules)

    def test_topic_reaches_kickoff(self):
        fake_crewai, fake_agents, fake_tasks = MagicMock(), MagicMock(), MagicMock()
        modules = {"crewai": fake_crewai, "agents": fake_agents, "tasks": fake_tasks}
        with patch.dict(sys.modules, modules):
            with contextlib.redirect_stdout(io.StringIO()):
                crew.main(["--topic", "Solar power"])
        fake_crewai.Crew.return_value.kickoff.assert_called_once_with(
            inputs={"topic": "Solar power"}
        )

    def test_research_output_follows_the_topic(self):
        fake_crewai = MagicMock()
        modules = {"crewai": fake_crewai, "agents": MagicMock(), "tools": MagicMock()}
        with patch.dict(sys.modules, modules):
            sys.modules.pop("tasks", None)
            importlib.import_module("tasks")
        expected = fake_crewai.Task.call_args_list[0].kwargs["expected_output"]
        self.assertIn("{topic}", expected)


if __name__ == "__main__":
    unittest.main()
