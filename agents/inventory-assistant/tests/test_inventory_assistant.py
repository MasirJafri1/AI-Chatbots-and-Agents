"""Comprehensive offline tests for the Inventory Assistant agent."""
from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import MagicMock, patch

from agent import InventoryAgent
from app import main as cli_main
from db import DEFAULT_SEED_PRODUCTS, ensure_database, get_readonly_connection
from guardrails import ToolCallLimitError, ToolCallTracker, is_write_or_mutation_request
from providers import (
    BaseToolCallingProvider,
    OfflineMockProvider,
    OpenAIToolCallingProvider,
    ProviderResponse,
    ToolCallRequest,
)
from tools import (
    execute_tool,
    get_category_summary,
    get_inventory_value,
    get_openai_tool_specs,
    get_stock_quantity,
    list_low_stock_items,
    search_product,
)


class DatabaseAndReadOnlyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test_inventory.db"
        ensure_database(self.db_path)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_seed_populates_expected_products(self) -> None:
        with closing(get_readonly_connection(self.db_path)) as conn:
            count = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
        self.assertEqual(count, len(DEFAULT_SEED_PRODUCTS))

    def test_readonly_connection_blocks_writes(self) -> None:
        with closing(get_readonly_connection(self.db_path)) as conn:
            with self.assertRaises(sqlite3.OperationalError):
                conn.execute("DELETE FROM products")
            with self.assertRaises(sqlite3.OperationalError):
                conn.execute(
                    "INSERT INTO products (sku, name, category, quantity, unit_price, reorder_level, location) "
                    "VALUES ('X-1', 'Hack', 'Test', 1, 1.0, 1, 'Z1')"
                )


class ToolsAndValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test_inventory.db"
        ensure_database(self.db_path)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_search_product_matches_and_not_found(self) -> None:
        res = search_product("keyboard", db_path=self.db_path)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["count"], 2)
        names = {p["name"] for p in res["products"]}
        self.assertEqual(names, {"Mechanical Keyboard", "Wireless Keyboard"})

        missing = search_product("quantum-flux-capacitor", db_path=self.db_path)
        self.assertEqual(missing["status"], "not_found")
        self.assertEqual(missing["count"], 0)

    def test_get_stock_quantity_exact_and_partial(self) -> None:
        res = get_stock_quantity("keyboard", db_path=self.db_path)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["total_quantity"], 20)  # 14 Mechanical + 6 Wireless
        self.assertEqual(res["count"], 2)

        zero_stock = get_stock_quantity("Noise-Cancelling Headset", db_path=self.db_path)
        self.assertEqual(zero_stock["status"], "ok")
        self.assertEqual(zero_stock["total_quantity"], 0)
        self.assertFalse(zero_stock["matches"][0]["in_stock"])

        unknown = get_stock_quantity("Nonexistent Widget", db_path=self.db_path)
        self.assertEqual(unknown["status"], "not_found")
        self.assertEqual(unknown["total_quantity"], 0)

    def test_list_low_stock_items_threshold_and_category(self) -> None:
        res = list_low_stock_items(threshold=10, db_path=self.db_path)
        self.assertEqual(res["status"], "ok")
        self.assertTrue(all(item["quantity"] < 10 for item in res["items"]))
        skus = {item["sku"] for item in res["items"]}
        self.assertIn("ELEC-HD-01", skus)  # qty 0
        self.assertIn("ELEC-KB-02", skus)  # qty 6
        self.assertNotIn("ELEC-KB-01", skus)  # qty 14

        elec_low = list_low_stock_items(threshold=10, category="Electronics", db_path=self.db_path)
        self.assertTrue(all(item["category"] == "Electronics" for item in elec_low["items"]))

    def test_get_category_summary_all_and_single(self) -> None:
        all_summary = get_category_summary(db_path=self.db_path)
        self.assertEqual(all_summary["status"], "ok")
        self.assertEqual(len(all_summary["categories"]), 5)

        elec = get_category_summary(category="Electronics", db_path=self.db_path)
        self.assertEqual(elec["status"], "ok")
        self.assertEqual(elec["categories"][0]["product_count"], 6)
        self.assertEqual(len(elec["products"]), 6)

        missing = get_category_summary(category="Apparel", db_path=self.db_path)
        self.assertEqual(missing["status"], "not_found")

    def test_get_inventory_value_matches_manual_sum(self) -> None:
        expected_total = round(sum(row[3] * row[4] for row in DEFAULT_SEED_PRODUCTS), 2)
        expected_units = sum(row[3] for row in DEFAULT_SEED_PRODUCTS)

        val = get_inventory_value(db_path=self.db_path)
        self.assertEqual(val["status"], "ok")
        self.assertEqual(val["total_value"], expected_total)
        self.assertEqual(val["total_units"], expected_units)
        self.assertEqual(val["sku_count"], len(DEFAULT_SEED_PRODUCTS))

    def test_execute_tool_validates_arguments_and_rejects_unknown_tools(self) -> None:
        bad_tool = execute_tool("drop_database", {}, db_path=self.db_path)
        self.assertEqual(bad_tool["status"], "error")

        empty_query = execute_tool("search_product", {"query": "   "}, db_path=self.db_path)
        self.assertEqual(empty_query["status"], "error")

        bad_threshold = execute_tool("list_low_stock_items", {"threshold": -5}, db_path=self.db_path)
        self.assertEqual(bad_threshold["status"], "error")

        specs = get_openai_tool_specs()
        self.assertEqual(
            {s["function"]["name"] for s in specs},
            {
                "search_product",
                "get_stock_quantity",
                "list_low_stock_items",
                "get_category_summary",
                "get_inventory_value",
            },
        )


class GuardrailsAndAgentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test_inventory.db"
        ensure_database(self.db_path)
        self.agent = InventoryAgent(db_path=self.db_path, provider=OfflineMockProvider())

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_example_queries_tool_selection_and_grounding(self) -> None:
        q1 = self.agent.ask("How many keyboards are currently available?")
        self.assertEqual(q1.stopped_reason, "completed")
        self.assertEqual(q1.tool_calls[0].name, "get_stock_quantity")
        self.assertIn("20 units", q1.answer)
        self.assertIn("Mechanical Keyboard", q1.answer)
        self.assertIn("Wireless Keyboard", q1.answer)

        q2 = self.agent.ask("Which products have fewer than ten units?")
        self.assertEqual(q2.tool_calls[0].name, "list_low_stock_items")
        self.assertEqual(q2.tool_calls[0].arguments["threshold"], 10)
        self.assertIn("Wireless Keyboard", q2.answer)

        q3 = self.agent.ask("Show all products in the electronics category.")
        self.assertEqual(q3.tool_calls[0].name, "get_category_summary")
        self.assertEqual(q3.tool_calls[0].arguments["category"], "Electronics")
        self.assertIn("Ergonomic Mouse", q3.answer)

        q4 = self.agent.ask("What is the total inventory value?")
        self.assertEqual(q4.tool_calls[0].name, "get_inventory_value")
        expected = get_inventory_value(db_path=self.db_path)["total_value"]
        self.assertIn(f"${expected:,.2f}", q4.answer)

    def test_unknown_product_and_unsupported_queries(self) -> None:
        unknown = self.agent.ask("How many hoverboards are in stock?")
        self.assertEqual(unknown.tool_calls[0].result["status"], "not_found")
        self.assertIn("No product matching", unknown.answer)

        off_topic = self.agent.ask("What is the weather in Tokyo?")
        self.assertEqual(off_topic.tool_calls, [])
        self.assertIn("read-only inventory assistant", off_topic.answer)

    def test_write_requests_are_rejected_and_db_unchanged(self) -> None:
        before = get_inventory_value(db_path=self.db_path)
        for prompt in (
            "Add 50 Mechanical Keyboards to stock",
            "Update Wireless Keyboard quantity to 100",
            "Delete all items in Electronics",
            "Order 10 new monitors",
        ):
            blocked, _ = is_write_or_mutation_request(prompt)
            self.assertTrue(blocked, msg=f"Expected mutation block for: {prompt}")
            res = self.agent.ask(prompt)
            self.assertEqual(res.stopped_reason, "blocked_write_request")
            self.assertEqual(res.tool_calls, [])

        # Ensure "reorder level" read-only phrasing is NOT falsely blocked.
        allowed, _ = is_write_or_mutation_request("Show items below reorder level")
        self.assertFalse(allowed)

        after = get_inventory_value(db_path=self.db_path)
        self.assertEqual(before, after)

    def test_tool_call_tracker_and_loop_limit(self) -> None:
        tracker = ToolCallTracker(max_steps=6, max_identical_calls=2)
        tracker.record("search_product", {"query": "keyboard"})
        tracker.record("search_product", {"query": "keyboard"})
        with self.assertRaises(ToolCallLimitError):
            tracker.record("search_product", {"query": "keyboard"})

        class LoopingProvider(BaseToolCallingProvider):
            def next_step(self, messages, tool_specs):
                return ProviderResponse(
                    tool_calls=[
                        ToolCallRequest(
                            id="loop_1",
                            name="get_inventory_value",
                            arguments={},
                        )
                    ]
                )

        loop_agent = InventoryAgent(
            db_path=self.db_path,
            provider=LoopingProvider(),
            max_steps=6,
            max_identical_calls=2,
        )
        res = loop_agent.ask("What is the total inventory value?")
        self.assertEqual(res.stopped_reason, "tool_limit_exceeded")
        self.assertEqual(len(res.tool_calls), 2)

    def test_openai_provider_with_mocked_http(self) -> None:
        first_resp = MagicMock()
        first_resp.json.return_value = {
            "choices": [
                {
                    "message": {
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "call_abc",
                                "type": "function",
                                "function": {
                                    "name": "get_stock_quantity",
                                    "arguments": json.dumps({"product_name": "Ergonomic Mouse"}),
                                },
                            }
                        ],
                    }
                }
            ]
        }
        second_resp = MagicMock()
        second_resp.json.return_value = {
            "choices": [
                {
                    "message": {
                        "content": "There are 999 units of Ergonomic Mouse available at Aisle A2.",
                        "tool_calls": [],
                    }
                }
            ]
        }

        with patch("providers.requests.post", side_effect=[first_resp, second_resp]) as mock_post:
            provider = OpenAIToolCallingProvider(api_key="test-key-offline", model="gpt-4o-mini")
            agent = InventoryAgent(db_path=self.db_path, provider=provider)
            res = agent.ask("How many Ergonomic Mouse units are in stock?")

        self.assertEqual(mock_post.call_count, 2)
        self.assertEqual(res.stopped_reason, "completed")
        self.assertEqual(res.tool_calls[0].name, "get_stock_quantity")
        self.assertEqual(res.tool_calls[0].result["total_quantity"], 25)
        self.assertIn("25", res.answer)
        self.assertNotIn("999", res.answer)

    def test_cli_single_query_runs_end_to_end(self) -> None:
        exit_code = cli_main(
            [
                "--db",
                str(self.db_path),
                "--provider",
                "offline",
                "--query",
                "What is the total inventory value?",
                "--show-tools",
            ]
        )
        self.assertEqual(exit_code, 0)

    def test_regression_1_written_threshold_twelve(self) -> None:
        res = self.agent.ask("Which products have fewer than twelve units?")
        self.assertEqual(res.stopped_reason, "completed")
        self.assertEqual(res.tool_calls[0].name, "list_low_stock_items")
        self.assertEqual(res.tool_calls[0].arguments["threshold"], 12)
        self.assertIn("1TB NVMe External SSD", res.answer)

    def test_regression_2_unknown_category_not_widened(self) -> None:
        res = self.agent.ask("What is the total inventory value for Apparel?")
        self.assertEqual(res.stopped_reason, "completed")
        self.assertEqual(res.tool_calls[0].name, "get_inventory_value")
        self.assertEqual(res.tool_calls[0].arguments["category"], "Apparel")
        self.assertEqual(res.tool_calls[0].result["status"], "not_found")
        self.assertIn("Apparel", res.answer)

    def test_regression_3_alphabetical_order_query_allowed(self) -> None:
        blocked, _ = is_write_or_mutation_request(
            "List products in Electronics in alphabetical order"
        )
        self.assertFalse(blocked)
        res = self.agent.ask("List products in Electronics in alphabetical order")
        self.assertEqual(res.stopped_reason, "completed")
        self.assertEqual(res.tool_calls[0].name, "get_category_summary")
        self.assertIn("Ergonomic Mouse", res.answer)

    def test_regression_4_sqlite_path_with_hash_and_question_mark(self) -> None:
        special_path = Path(self.tmp_dir.name) / "inventory#demo?v=1.db"
        ensure_database(special_path)
        with closing(get_readonly_connection(special_path)) as conn:
            count = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
        self.assertEqual(count, len(DEFAULT_SEED_PRODUCTS))

    def test_regression_5_stock_query_with_units_word(self) -> None:
        res = self.agent.ask("How many Ergonomic Mouse units are in stock?")
        self.assertEqual(res.stopped_reason, "completed")
        self.assertEqual(res.tool_calls[0].name, "get_stock_quantity")
        self.assertEqual(res.tool_calls[0].result["status"], "ok")
        self.assertEqual(res.tool_calls[0].result["total_quantity"], 25)
        self.assertIn("25 units", res.answer)

    def test_regression_6_malformed_json_tool_arguments_rejected(self) -> None:
        first_resp = MagicMock()
        first_resp.json.return_value = {
            "choices": [
                {
                    "message": {
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "call_bad_json",
                                "type": "function",
                                "function": {
                                    "name": "get_inventory_value",
                                    "arguments": '{"category":"Electronics"',
                                },
                            }
                        ],
                    }
                }
            ]
        }
        second_resp = MagicMock()
        second_resp.json.return_value = {
            "choices": [
                {
                    "message": {
                        "content": "The tool call failed due to invalid JSON arguments.",
                        "tool_calls": [],
                    }
                }
            ]
        }

        with patch("providers.requests.post", side_effect=[first_resp, second_resp]):
            provider = OpenAIToolCallingProvider(api_key="test-key-offline", model="gpt-4o-mini")
            agent = InventoryAgent(db_path=self.db_path, provider=provider)
            res = agent.ask("What is the total inventory value for Electronics?")

        self.assertEqual(res.tool_calls[0].result["status"], "error")
        self.assertIn("Invalid JSON arguments", res.tool_calls[0].result["error"])

    def test_regression_7_interactive_session_survives_provider_error(self) -> None:
        import io
        from contextlib import redirect_stdout

        buf = io.StringIO()
        with (
            patch("builtins.input", side_effect=["What is the total inventory value?", "How many keyboards are in stock?", "quit"]),
            patch(
                "agent.InventoryAgent.ask",
                side_effect=[
                    RuntimeError("temporary timeout"),
                    self.agent.ask("How many keyboards are in stock?"),
                ],
            ),
            redirect_stdout(buf),
        ):
            exit_code = cli_main(["--db", str(self.db_path), "--provider", "offline"])

        self.assertEqual(exit_code, 0)
        output = buf.getvalue()
        self.assertIn("Provider request failed", output)
        self.assertIn("20 units", output)

    def test_regression_8_readme_documents_openai_api_key_setup(self) -> None:
        readme = (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")
        self.assertIn("set `OPENAI_API_KEY`", readme)

    def test_offline_category_scope_and_product_phrase(self) -> None:
        for query in (
            "List products in Apparel in alphabetical order",
            "Show low stock items in Apparel",
            "What is the inventory value for Apparel?",
        ):
            with self.subTest(query=query):
                result = self.agent.ask(query)
                self.assertEqual(result.tool_calls[0].arguments["category"], "Apparel")
                self.assertEqual(result.tool_calls[0].result["status"], "not_found")
                self.assertIn("Apparel", result.answer)
        found = self.agent.ask("Please how many Ergonomic Mice are in stock?")
        self.assertIn("25 units", found.answer)
        empty = list_low_stock_items(threshold=0, category="Electronics", db_path=self.db_path)
        self.assertEqual(empty["status"], "ok")
        self.assertEqual(empty["items"], [])

    def test_provider_can_neither_invent_numbers_nor_widen_a_category(self) -> None:
        provider = MagicMock()
        provider.next_step.side_effect = [
            ProviderResponse(content="There are 999 units."),
            ProviderResponse(tool_calls=[ToolCallRequest("value", "get_inventory_value", {})]),
            ProviderResponse(content="All inventory is worth $999."),
        ]
        agent = InventoryAgent(db_path=self.db_path, provider=provider)
        no_tool = agent.ask("How many keyboards are available?")
        self.assertNotIn("999", no_tool.answer)
        self.assertIn("No inventory data was retrieved", no_tool.answer)
        missing = agent.ask("What is the total inventory value for Apparel?")
        self.assertEqual(missing.tool_calls[0].arguments["category"], "Apparel")
        self.assertEqual(missing.tool_calls[0].result["status"], "not_found")
        self.assertNotIn("999", missing.answer)
        self.assertIn("Apparel", missing.answer)


if __name__ == "__main__":
    unittest.main()
