"""Offline tests for the flowchart generator. No network, no model key."""

import unittest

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


if __name__ == "__main__":
    unittest.main()
