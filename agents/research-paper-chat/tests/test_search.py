import unittest
from unittest import mock

from search import get_research_result


class ResearchSearchTests(unittest.TestCase):
    def setUp(self):
        self.assistant = mock.Mock()
        self.assistant.run.return_value.content = "Research result"

    def test_no_request_before_submission(self):
        result = get_research_result(
            self.assistant, "machine learning", False
        )

        self.assertIsNone(result)
        self.assistant.run.assert_not_called()

    def test_valid_submission_runs_once(self):
        result = get_research_result(
            self.assistant, "machine learning", True
        )

        self.assertEqual(result, "Research result")
        self.assistant.run.assert_called_once_with(
            "machine learning", stream=False
        )

    def test_empty_query_is_rejected(self):
        result = get_research_result(self.assistant, "", True)

        self.assertIsNone(result)
        self.assistant.run.assert_not_called()

    def test_whitespace_query_is_rejected(self):
        result = get_research_result(self.assistant, "   \n  ", True)

        self.assertIsNone(result)
        self.assistant.run.assert_not_called()

    def test_query_is_stripped_before_submission(self):
        get_research_result(
            self.assistant, "  machine learning  ", True
        )

        self.assistant.run.assert_called_once_with(
            "machine learning", stream=False
        )

    def test_previous_result_preserved_without_submission(self):
        previous = "Previous research result"

        result = get_research_result(
            self.assistant, "another query", False, previous
        )

        self.assertEqual(result, previous)
        self.assistant.run.assert_not_called()

    def test_previous_result_preserved_for_empty_query(self):
        previous = "Previous research result"

        result = get_research_result(
            self.assistant, "   ", True, previous
        )

        self.assertEqual(result, previous)
        self.assistant.run.assert_not_called()


if __name__ == "__main__":
    unittest.main()