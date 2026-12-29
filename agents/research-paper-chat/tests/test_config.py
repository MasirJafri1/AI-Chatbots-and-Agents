import os
import unittest
from unittest import mock

from config import get_groq_api_key


class GetGroqApiKeyTests(unittest.TestCase):
    def test_missing_key_raises(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValueError):
                get_groq_api_key()

    def test_empty_key_raises(self):
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": ""}, clear=True):
            with self.assertRaises(ValueError):
                get_groq_api_key()

    def test_whitespace_only_key_raises(self):
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": "   "}, clear=True):
            with self.assertRaises(ValueError):
                get_groq_api_key()

    def test_valid_key_returned_stripped(self):
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": "  test-key  "}, clear=True):
            self.assertEqual(get_groq_api_key(), "test-key")


if __name__ == "__main__":
    unittest.main()