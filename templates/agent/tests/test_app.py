import unittest

from app import run


class AgentTests(unittest.TestCase):
    def test_run(self):
        self.assertEqual(run(" hello "), "hello")
