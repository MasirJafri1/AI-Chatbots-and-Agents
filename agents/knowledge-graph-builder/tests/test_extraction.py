import json
import os
import unittest
from unittest.mock import Mock, patch

import networkx as nx
import requests

from extraction import MAX_TEXT, ExtractionError, build_graph, offline_extract, openai_extract


class GraphTests(unittest.TestCase):
    def setUp(self):
        self.text = "Nova created Atlas. Nova supports Atlas."
        self.edge = dict(source="Nova", label="created", target="Atlas", evidence="Nova created Atlas.")
        self.data = {"entities": ["Nova", "Atlas"], "relationships": [self.edge]}

    def test_offline_directed_example(self):
        text = "Atlas was created by Nova Labs. Ember is a database written in Atlas."
        graph, skipped = build_graph(text, offline_extract)
        self.assertEqual(skipped, 0)
        self.assertEqual(set(graph.edges(keys=True)), {
            ("nova labs", "atlas", "created"),
            ("ember", "database", "is a"),
            ("ember", "atlas", "written in"),
        })

    @patch.dict(os.environ, {"OPENAI_API_KEY": "test-placeholder"})
    @patch("extraction.requests.post")
    def test_mocked_model_merges_duplicates_and_exports_parallel_edges(self, post):
        self.data["entities"].extend(["  NOVA ", "atlas"])
        self.data["relationships"].extend([
            dict(self.edge, source="NOVA"),
            dict(self.edge, label="supports", evidence="Nova supports Atlas."),
        ])
        post.return_value.json.return_value = {
            "choices": [{"message": {"content": json.dumps(self.data)}}]
        }
        graph, skipped = build_graph(self.text, openai_extract)
        self.assertEqual(skipped, 0)
        self.assertEqual(len(graph), 2)
        self.assertEqual(graph.nodes["nova"]["label"], "Nova")
        self.assertEqual(graph.number_of_edges(), 2)
        self.assertEqual(post.call_args.kwargs["json"]["messages"][-1]["content"], self.text)
        exported = json.dumps(nx.node_link_data(graph, edges="edges"))
        restored = nx.node_link_graph(json.loads(exported), edges="edges")
        self.assertTrue(restored.is_directed())
        self.assertEqual(restored["nova"]["atlas"]["created"]["evidence"], self.edge["evidence"])
        self.assertFalse(restored.has_edge("atlas", "nova"))

    def test_rejects_invalid_rows_without_creating_phantom_nodes(self):
        self.data["entities"].extend(["At", None, "Mars"])
        self.data["relationships"].extend([
            None, {}, dict(self.edge, target="Mars"), dict(self.edge, label="invented"),
            dict(self.edge, evidence="Nova created"), dict(self.edge, evidence="Fake quote"),
        ])
        graph, skipped = build_graph(self.text, Mock(return_value=self.data))
        self.assertEqual(skipped, 9)
        self.assertEqual(set(graph.nodes), {"nova", "atlas"})
        self.assertEqual(list(graph.edges()), [("nova", "atlas")])

    def test_direction_in_active_and_passive_voice(self):
        for text in ("Nova created Atlas.", "Atlas was created by Nova."):
            with self.subTest(text=text):
                self.data["relationships"] = [
                    dict(self.edge, evidence=text),
                    dict(self.edge, source="Atlas", target="Nova", evidence=text),
                ]
                graph, skipped = build_graph(text, Mock(return_value=self.data))
                self.assertEqual(list(graph.edges(keys=True)), [("nova", "atlas", "created")])
                self.assertEqual(skipped, 1)

    def test_negated_claims_are_skipped(self):
        for text, label in [
            ("Nova did not create Atlas.", "create"),
            ("Nova didn’t create Atlas.", "create"),
            ("Nova never created Atlas.", "created"),
            ("Atlas was not created by Nova.", "created"),
            ("Nova did not create Atlas.", "did not create"),
            ("It is false that Nova created Atlas.", "created"),
        ]:
            with self.subTest(text=text):
                self.data["relationships"] = [dict(self.edge, label=label, evidence=text)]
                graph, skipped = build_graph(text, Mock(return_value=self.data))
                self.assertEqual((graph.number_of_edges(), skipped), (0, 1))

    def test_short_quote_cannot_hide_negation(self):
        text = "It is not true that Nova created Atlas. Nova supports Atlas."
        self.data["relationships"].append(dict(self.edge, label="supports", evidence="Nova supports Atlas."))
        graph, skipped = build_graph(text, Mock(return_value=self.data))
        self.assertEqual(list(graph.edges(keys=True)), [("nova", "atlas", "supports")])
        self.assertEqual(skipped, 1)

    def test_unrelated_mentions_do_not_supply_a_target(self):
        text = "Nova created Ember. Atlas uses Ember."
        self.data["relationships"] = [dict(self.edge, evidence=text)]
        graph, skipped = build_graph(text, Mock(return_value=self.data))
        self.assertEqual((graph.number_of_edges(), skipped), (0, 1))

    def test_invalid_input_never_calls_provider(self):
        provider = Mock()
        for text in ("  ", "x" * (MAX_TEXT + 1)):
            with self.assertRaises(ExtractionError):
                build_graph(text, provider)
        provider.assert_not_called()

    def test_bad_shapes_and_limits(self):
        for response in (None, [], {}, {"entities": {}, "relationships": []},
                         {"entities": ["x"] * 61, "relationships": []}):
            with self.assertRaises(ExtractionError):
                build_graph("x", Mock(return_value=response))

    @patch.dict(os.environ, {"OPENAI_API_KEY": "test-placeholder"})
    @patch("extraction.requests.post")
    def test_bad_provider_output_and_timeout(self, post):
        for payload in ({"choices": []}, {"choices": [{"message": {"content": "not JSON"}}]}):
            post.return_value.json.return_value = payload
            with self.assertRaises(ExtractionError):
                build_graph(self.text, openai_extract)
        post.side_effect = requests.Timeout("private diagnostic")
        with self.assertRaisesRegex(ExtractionError, "AI request failed"):
            build_graph(self.text, openai_extract)

    def test_empty_result(self):
        graph, skipped = build_graph("Nothing to extract.", offline_extract)
        self.assertEqual((len(graph), skipped), (0, 0))
