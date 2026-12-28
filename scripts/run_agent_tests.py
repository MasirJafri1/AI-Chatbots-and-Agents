"""Run the agent's offline tests with its own virtual environment."""
import sys
import unittest
from pathlib import Path


def main():
    agent = Path.cwd()
    sys.path.insert(0, str(agent))
    suite = unittest.defaultTestLoader.discover(str(agent / "tests"), pattern="test_*.py")
    if suite.countTestCases() == 0:
        print("No tests discovered. Add meaningful offline tests.", file=sys.stderr)
        return 1
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if result.testsRun <= len(result.skipped):
        print("All tests were skipped; no behavior was tested.", file=sys.stderr)
        return 1
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
