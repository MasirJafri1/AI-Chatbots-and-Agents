"""Offline tests for the flowchart generator. No network, no model key."""

import os
import unittest
import urllib.error
from unittest import mock

import app
import flowchart

SEQUENTIAL = "Open the form. Fill in the fields. Submit the form."
BRANCHING = (
    "A user enters login credentials. "
    "If the credentials are valid, redirect to the dashboard. "
    "Otherwise, display an error."
)
LOOPING = "Read the next record. While records remain, update the total. Save the total."


class GeneratorTest(unittest.TestCase):
    def test_sequential_process(self):
        source = flowchart.generate(SEQUENTIAL)
        self.assertTrue(source.startswith("flowchart TD"))
        self.assertIn('s1["Open the form"]', source)
        self.assertIn('s2["Fill in the fields"]', source)
        self.assertIn('s3["Submit the form"]', source)
        self.assertIn("start --> s1", source)
        self.assertIn("s3 --> finish", source)
        self.assertEqual(flowchart.validate_mermaid(source), (True, "ok"))

    def test_decision_branches(self):
        source = flowchart.generate(BRANCHING)
        self.assertIn('d2{"If the credentials are valid, redirect to the dashboard?"}', source)
        self.assertIn("d2 -->|Yes| finish", source)
        self.assertIn("d2 -->|No| alt2", source)
        self.assertIn('alt2["display an error"]', source)
        self.assertIn("alt2 --> finish", source)
        self.assertEqual(flowchart.validate_mermaid(source), (True, "ok"))

    def test_loop_has_a_back_edge(self):
        source = flowchart.generate(LOOPING)
        self.assertIn('l2[/"While records remain, update the total"/]', source)
        self.assertIn("l2 -->|again| s1", source)
        self.assertIn("l2 --> s3", source)
        self.assertEqual(flowchart.validate_mermaid(source), (True, "ok"))

    def test_unsafe_characters_are_removed_from_labels(self):
        source = flowchart.generate("Click <script>alert(1)</script> then continue.")
        self.assertNotIn("<", source)
        self.assertNotIn(">", source.replace("-->", "").replace("|Yes|", "").replace("|No|", ""))
        self.assertEqual(flowchart.validate_mermaid(source)[0], True)

    def test_empty_description_is_refused(self):
        with self.assertRaises(flowchart.DiagramError):
            flowchart.generate("   ")


class ValidatorTest(unittest.TestCase):
    def test_rejects_missing_header(self):
        ok, message = flowchart.validate_mermaid('start --> finish')
        self.assertFalse(ok)
        self.assertIn("flowchart", message)

    def test_rejects_undefined_node(self):
        ok, message = flowchart.validate_mermaid(
            "flowchart TD\n    start([Start])\n    start --> nowhere\n"
        )
        self.assertFalse(ok)
        self.assertIn("undefined", message)

    def test_rejects_script_markup(self):
        ok, message = flowchart.validate_mermaid(
            'flowchart TD\n    start([Start])\n    s1["<script>alert(1)</script>"]\n    start --> s1\n'
        )
        self.assertFalse(ok)

    def test_rejects_unknown_line(self):
        ok, message = flowchart.validate_mermaid(
            "flowchart TD\n    start([Start])\n    this is not a diagram line\n"
        )
        self.assertFalse(ok)
        self.assertIn("not valid diagram syntax", message)


class ModelPathTest(unittest.TestCase):
    def test_valid_model_response_is_returned(self):
        good = "flowchart TD\n    start([Start])\n    s1[\"Step\"]\n    start --> s1\n    s1 --> finish\n    finish([Done])\n"
        source = flowchart.generate_with_model("anything", lambda prompt: good)
        self.assertEqual(source, good)

    def test_invalid_model_response_is_refused(self):
        with self.assertRaises(flowchart.DiagramError) as caught:
            flowchart.generate_with_model("anything", lambda prompt: "here is your diagram!")
        self.assertIn("usable diagram", str(caught.exception))

    def test_model_prompt_carries_the_description(self):
        seen = {}

        def client(prompt):
            seen["prompt"] = prompt
            return "flowchart TD\n    start([Start])\n    finish([Done])\n    start --> finish\n"

        flowchart.generate_with_model("Reset the password.", client)
        self.assertIn("Reset the password.", seen["prompt"])
        self.assertIn("flowchart TD", seen["prompt"])


class AppTest(unittest.TestCase):
    def test_run_generates_source(self):
        source = app.run(SEQUENTIAL)
        self.assertIn('s1["Open the form"]', source)

    def test_run_rejects_empty_input(self):
        with self.assertRaises(flowchart.DiagramError):
            app.run("")

    def test_export_ends_with_one_newline(self):
        source = flowchart.generate(SEQUENTIAL)
        exported = flowchart.export_source(source)
        self.assertTrue(exported.endswith("\n"))
        self.assertFalse(exported.endswith("\n\n"))

    def test_export_refuses_invalid_source(self):
        with self.assertRaises(flowchart.DiagramError):
            flowchart.export_source("not a diagram")


class NodeValidationTest(unittest.TestCase):
    """validate_mermaid checks a node declaration whole, not just its opening."""

    def test_rejects_unclosed_label(self):
        ok, message = flowchart.validate_mermaid(
            'flowchart TD\n    start([Start])\n    n1["Unclosed label\n'
        )
        self.assertFalse(ok)
        self.assertIn("not valid diagram syntax", message)

    def test_rejects_trailing_junk_after_a_node(self):
        ok, message = flowchart.validate_mermaid(
            "flowchart TD\n    start([Start])\n    n1{Decision? garbage ) ]\n"
        )
        self.assertFalse(ok)
        self.assertIn("not valid diagram syntax", message)

    def test_accepts_every_shape_the_renderer_emits(self):
        for description in (SEQUENTIAL, BRANCHING, LOOPING):
            with self.subTest(description=description):
                source = flowchart.generate(description)
                self.assertEqual(flowchart.validate_mermaid(source), (True, "ok"))

    def test_model_output_with_an_unclosed_label_is_refused(self):
        bad = 'flowchart TD\n    start([Start])\n    n1["Unclosed label\n    start --> n1\n'
        with self.assertRaises(flowchart.DiagramError):
            flowchart.generate_with_model("anything", lambda prompt: bad)


class BranchReadingTest(unittest.TestCase):
    """How a clause is read decides which way the arrows go."""

    def test_elsewhere_is_not_an_else_branch(self):
        source = flowchart.generate("If the ticket is elsewhere, archive it.")
        # The condition keeps its whole sentence: "elsewhere" is not read as an
        # "else" that cuts the label in half and invents a No branch.
        self.assertIn('d1{"If the ticket is elsewhere, archive it?"}', source)
        self.assertNotIn("alt1[", source)

    def test_if_not_attaches_to_the_preceding_decision(self):
        source = flowchart.generate(
            "If the credentials are valid, redirect to the dashboard. "
            "If not, show an error. Log the attempt."
        )
        self.assertEqual(source.count("{" ), 1)
        self.assertIn('alt1["show an error"]', source)
        self.assertIn("alt1 --> s2", source)
        self.assertIn('s2["Log the attempt"]', source)

    def test_a_standalone_if_not_is_a_decision_of_its_own(self):
        source = flowchart.generate("If not authenticated, redirect to login. Show the dashboard.")
        # "If not authenticated" carries its own condition, so the redirect is
        # what the condition sends you to, and the rest of the process is what
        # happens when it does not hold.
        self.assertIn('d1{"If not authenticated?"}', source)
        self.assertIn('yes1["redirect to login"]', source)
        self.assertIn("d1 -->|Yes| yes1", source)
        self.assertIn("yes1 --> finish", source)
        self.assertIn("d1 -->|No| s2", source)
        self.assertIn('s2["Show the dashboard"]', source)
        self.assertEqual(flowchart.validate_mermaid(source), (True, "ok"))

    def test_a_negative_condition_keeps_its_branches_apart(self):
        source = flowchart.generate(
            "If not authenticated, redirect to login. Otherwise, show dashboard."
        )
        self.assertIn('yes1["redirect to login"]', source)
        self.assertIn('alt1["show dashboard"]', source)
        self.assertIn("d1 -->|Yes| yes1", source)
        self.assertIn("d1 -->|No| alt1", source)
        # Each branch runs only its own action: neither reaches the other's.
        edges = [line.strip() for line in source.splitlines() if "-->" in line]
        self.assertEqual([e for e in edges if e.startswith("yes1")], ["yes1 --> finish"])
        self.assertEqual([e for e in edges if e.startswith("alt1")], ["alt1 --> finish"])
        self.assertEqual(flowchart.validate_mermaid(source), (True, "ok"))

    def test_negative_decision_branches_rejoin_at_shared_step(self):
        source = flowchart.generate(
            "If not approved, notify the reviewer. Otherwise, archive the request. "
            "In either case, log the attempt."
        )
        edges = [line.strip() for line in source.splitlines() if "-->" in line]
        self.assertIn("d1 -->|Yes| yes1", edges)
        self.assertIn("d1 -->|No| alt1", edges)
        self.assertEqual([e for e in edges if e.startswith("yes1")], ["yes1 --> s2"])
        self.assertEqual([e for e in edges if e.startswith("alt1")], ["alt1 --> s2"])
        self.assertIn('s2["In either case, log the attempt"]', source)
        self.assertIn("s2 --> finish", edges)

    def test_negative_decision_rejoins_without_explicit_else_when_shared(self):
        source = flowchart.generate("If not approved, notify the reviewer. In either case, log the attempt.")
        self.assertIn("yes1 --> s2", source)
        self.assertIn("d1 -->|No| s2", source)
        self.assertNotIn("yes1 --> finish", source)

    def test_negative_decision_respects_explicit_stop_on_either_branch(self):
        for description, stop_edge, continue_edge in (
            ("If not approved, stop. Otherwise, archive it. Log the attempt.",
             "d1 -->|Yes| finish", "alt1 --> s2"),
            ("If not approved, notify the reviewer. Otherwise, stop. Log the attempt.",
             "d1 -->|No| finish", "yes1 --> s2"),
        ):
            with self.subTest(description=description):
                source = flowchart.generate(description)
                self.assertIn(stop_edge, source)
                self.assertIn(continue_edge, source)

    def test_loop_after_negative_decision_uses_previous_decision(self):
        source = flowchart.generate(
            "If not approved, stop. Otherwise, continue. While records remain, retry."
        )
        self.assertIn("l2 -->|again| d1", source)
        self.assertNotIn("l2 -->|again| l2", source)

    def test_a_loop_after_a_stopping_decision_repeats_that_decision(self):
        source = flowchart.generate(
            "If the form is valid, submit it; otherwise, stop. While the queue is not empty, retry."
        )
        self.assertIn("d1 -->|No| finish", source)
        # The back edge belongs to the decision, not to the finish node.
        self.assertIn("l2 -->|again| d1", source)
        self.assertNotIn("|again| finish", source)
        self.assertEqual(flowchart.validate_mermaid(source), (True, "ok"))

    def test_a_stop_branch_ends_the_process(self):
        source = flowchart.generate(
            "If the form is valid, submit it; otherwise, stop. Send the receipt."
        )
        self.assertIn("d1 -->|No| finish", source)
        self.assertNotIn("alt1[", source)
        self.assertIn('s2["Send the receipt"]', source)
        self.assertEqual(flowchart.validate_mermaid(source), (True, "ok"))

    def test_a_decision_that_stops_does_not_fall_through(self):
        source = flowchart.generate("If the request fails, stop. Retry once.")
        self.assertIn("d1 -->|Yes| finish", source)
        self.assertEqual(flowchart.validate_mermaid(source), (True, "ok"))


class _Response:
    """The small part of an HTTP response the model client uses."""

    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "_Response":
        return self

    def __exit__(self, *exc_info) -> bool:
        return False


MODEL_ENV = {"FLOWCHART_MODEL_URL": "https://model.example/v1", "FLOWCHART_MODEL_KEY": "test-key"}


class ModelClientTest(unittest.TestCase):
    """A failing model call is reported to the page, never raised past it."""

    def test_returns_the_text_field(self):
        body = b'{"text": "flowchart TD\\n    start([Start])"}'
        with mock.patch.dict(os.environ, MODEL_ENV), mock.patch(
            "urllib.request.urlopen", return_value=_Response(body)
        ):
            self.assertEqual(app.model_client("prompt"), "flowchart TD\n    start([Start])")

    def test_error_status_becomes_a_diagram_error(self):
        error = urllib.error.HTTPError("https://model.example/v1", 500, "boom", None, None)
        with mock.patch.dict(os.environ, MODEL_ENV), mock.patch(
            "urllib.request.urlopen", side_effect=error
        ), self.assertRaises(flowchart.DiagramError) as caught:
            app.model_client("prompt")
        self.assertIn("500", str(caught.exception))

    def test_unreachable_endpoint_becomes_a_diagram_error(self):
        error = urllib.error.URLError("connection refused")
        with mock.patch.dict(os.environ, MODEL_ENV), mock.patch(
            "urllib.request.urlopen", side_effect=error
        ), self.assertRaises(flowchart.DiagramError) as caught:
            app.model_client("prompt")
        self.assertIn("Could not reach", str(caught.exception))

    def test_timeout_becomes_a_diagram_error(self):
        with mock.patch.dict(os.environ, MODEL_ENV), mock.patch(
            "urllib.request.urlopen", side_effect=TimeoutError("timed out")
        ), self.assertRaises(flowchart.DiagramError):
            app.model_client("prompt")

    def test_malformed_json_becomes_a_diagram_error(self):
        with mock.patch.dict(os.environ, MODEL_ENV), mock.patch(
            "urllib.request.urlopen", return_value=_Response(b"<html>not json</html>")
        ), self.assertRaises(flowchart.DiagramError) as caught:
            app.model_client("prompt")
        self.assertIn("did not return JSON", str(caught.exception))

    def test_json_that_is_not_an_object_is_refused(self):
        with mock.patch.dict(os.environ, MODEL_ENV), mock.patch(
            "urllib.request.urlopen", return_value=_Response(b'["a", "b"]')
        ), self.assertRaises(flowchart.DiagramError):
            app.model_client("prompt")

    def test_a_non_string_text_field_is_refused(self):
        with mock.patch.dict(os.environ, MODEL_ENV), mock.patch(
            "urllib.request.urlopen", return_value=_Response(b'{"text": 42}')
        ), self.assertRaises(flowchart.DiagramError):
            app.model_client("prompt")

    def test_an_invalid_endpoint_is_reported_instead_of_raising(self):
        with mock.patch.dict(
            os.environ, {"FLOWCHART_MODEL_URL": "bad-url", "FLOWCHART_MODEL_KEY": "test-key"}
        ):
            with self.assertRaises(flowchart.DiagramError):
                app.model_client("prompt")

    def test_missing_configuration_is_reported(self):
        with mock.patch.dict(os.environ, {"FLOWCHART_MODEL_URL": "", "FLOWCHART_MODEL_KEY": ""}):
            with self.assertRaises(flowchart.DiagramError):
                app.model_client("prompt")


class SessionStateTest(unittest.TestCase):
    """The editor keeps its text across Streamlit reruns."""

    def test_remember_source_updates_both_copies(self):
        state = {}
        app.remember_source(state, "flowchart TD\n")
        self.assertEqual(state["source"], "flowchart TD\n")
        self.assertEqual(state["edited_source"], "flowchart TD\n")

    def test_remember_source_replaces_an_earlier_edit_on_regenerate(self):
        state = {"source": "old", "edited_source": "edited by hand"}
        app.remember_source(state, "new")
        self.assertEqual(state["edited_source"], "new")

    def test_an_edit_is_not_overwritten_by_reading_it_back(self):
        state = {}
        app.remember_source(state, "flowchart TD\n")
        state["edited_source"] = "flowchart TD\n    start([Start])\n"
        self.assertEqual(state["edited_source"], "flowchart TD\n    start([Start])\n")


if __name__ == "__main__":
    unittest.main()
