"""Direct CLI human-input policy, independent of terminal capabilities."""
import unittest
from unittest.mock import patch
from bootstrap_graph.human import ask_human


class NoninteractiveInputTests(unittest.TestCase):
    def test_does_not_touch_streams_or_wait(self):
        class UnusableStream:
            def __getattr__(self, name):
                raise AssertionError("Terminal access is forbidden")
        with patch("sys.stdin", UnusableStream()), patch("sys.stdout", UnusableStream()):
            for timeout in (0, 10):
                self.assertEqual(ask_human("Question", timeout),
                                 {"status": "unavailable", "answer": None})
