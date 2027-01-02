# Offline testing guide

This guide shows how to write and run tests for one agent without calling a real model, API, or database. You do not need an API key to follow the examples.

## 1. Where tests belong

Each agent is independent. Put its tests in that agent's own `tests/` directory:

```text
agents/
└── my-agent/
    ├── app.py
    ├── requirements.txt
    └── tests/
        └── test_app.py
```

Use filenames beginning with `test_` (for example, `test_app.py`). The repository's test runner discovers Python files matching `test_*.py` inside the current agent's `tests/` directory. The starter example is at `templates/agent/tests/test_app.py`; use it as a reference when creating a new agent.

## 2. What is a unit test?

A unit test checks one small piece of behavior. Python's built-in `unittest` framework provides:

- `unittest.TestCase`: a class for grouping related tests.
- Test methods whose names start with `test_`: methods that the test runner discovers.
- Assertions such as `assertEqual(actual, expected)`: checks that the result matches what you expect.

For example, if `app.py` contains:

```python
def clean_message(message):
    return message.strip()
```

Create `tests/test_app.py`:

```python
import unittest

from app import clean_message


class MessageTests(unittest.TestCase):
    def test_clean_message_removes_outer_spaces(self):
        self.assertEqual(clean_message("  hello  "), "hello")


if __name__ == "__main__":
    unittest.main()
```

Run this from the agent directory:

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

The test imports your agent module and checks its behavior. Keep test inputs synthetic; do not use real personal data.

## 3. Real API calls and mocked responses

A real API call sends a network request to a provider. It may need credentials, use quota, cost money, depend on network availability, and return changing results.

A mock replaces that external dependency with a predictable response during a test. This makes the test fast, repeatable, and usable offline. It checks how your code handles a response; it does not prove that the real provider is reachable or that your credentials work.

For example, suppose `app.py` has:

```python
def answer_question(client, question):
    return client.ask(question)
```

You can test it without a real client or API key:

```python
import unittest
from unittest.mock import Mock

from app import answer_question


class AnswerTests(unittest.TestCase):
    def test_returns_the_client_response(self):
        fake_client = Mock()
        fake_client.ask.return_value = "A mock answer"

        result = answer_question(fake_client, "What is a unit test?")

        self.assertEqual(result, "A mock answer")
        fake_client.ask.assert_called_once_with("What is a unit test?")
```

Pass a fake or mocked dependency into your code instead of constructing a live provider client in the test. The same approach can be used for HTTP clients, databases, file services, and other external systems. Avoid importing or initializing a provider in a way that makes the test require credentials.

## 4. Run the repository test runner

First, create and activate the agent's virtual environment and install that agent's dependencies as described in its README. Then change directory into the agent folder. For example:

```bash
cd agents/my-agent
python ../../scripts/run_agent_tests.py
```

Run the command from the agent directory, not from the repository root: the runner uses the current directory to find the agent's `tests/` folder. It discovers `test_*.py` files and runs them with `unittest` at verbosity 2.

On Windows PowerShell, the same Python command works after activating the environment with:

```powershell
.venv\Scripts\Activate.ps1
python ../../scripts/run_agent_tests.py
```

If you are already in the agent directory, do not repeat the `cd` command. For a quick check without the repository wrapper, you can also run `python -m unittest discover -s tests -p "test_*.py" -v`.

## 5. Understand the result

- `... ok`: that individual test passed. A dot by itself is only a progress marker; check the final summary before deciding whether the run succeeded.
- `FAIL`: a test ran, but an assertion did not match the expected result. Read the test name and the `AssertionError` / expected-versus-actual values.
- `ERROR`: the test could not complete, often because of an import error, missing dependency, or unexpected exception. Read the traceback from the bottom upward to find the exception and the line that raised it.
- `Ran N tests`: the number of tests executed.
- `FAILED (failures=..., errors=...)`: at least one test failed or errored. Fix the cause and rerun the command.
- `OK`: no test reported a failure or error. This does not by itself prove that useful tests ran: check that `Ran N tests` has a number greater than zero and look for `skipped=...`. If tests were skipped, review why before treating the run as complete.

If the runner reports that no tests were discovered, check that you ran it from the agent directory and that the files are inside `tests/` with names beginning with `test_`. If you see `ImportError: Start directory is not importable` mentioning the agent's `tests/` path, you may be in the wrong directory or the `tests/` folder may not exist; change to the agent directory and create the folder. If it reports that all tests were skipped, add at least one test that actually exercises behavior. The runner exits with status 0 for a successful run and status 1 when tests fail, no tests are found, or every test is skipped.

## 6. Before submitting

- Run the test command from the agent directory.
- Include meaningful tests for your agent's behavior; do not rely only on the unchanged scaffold sample.
- Mock external services so the tests need no API keys, paid requests, or network access.
- Include the command and a short summary of the test result in your pull request.
- If you separately tested a live provider, state that separately; passing offline tests does not verify a live integration.
