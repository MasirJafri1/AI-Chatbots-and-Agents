import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from core import MISSING, PRIORITIES, compare, normalize, parse_text, to_json, to_markdown
from extractor import extract

SAMPLES = Path(__file__).resolve().parents[1] / "samples"


def fake_client(payload):
    message = SimpleNamespace(content=json.dumps(payload))
    reply = SimpleNamespace(choices=[SimpleNamespace(message=message)])
    create = lambda **_: reply
    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


def samples():
    return {p.stem: parse_text(p.read_text(encoding="utf-8"))[0] for p in sorted(SAMPLES.glob("*.txt"))}


class ComparisonTests(unittest.TestCase):
    def test_units(self):
        self.assertEqual(normalize("storage", "1 TB SSD"), (1000, "GB"))
        self.assertEqual(normalize("weight", "1200 g"), (1.2, "kg"))
        self.assertEqual(normalize("price", "₹74,990"), (74990, "INR"))
        self.assertIsNone(normalize("storage", "512GB SSD + 1TB HDD"))

    def test_priority_changes_winner(self):
        self.assertIn("gamer", compare(samples(), PRIORITIES["gaming"])["verdict"])
        self.assertIn("ultralight", compare(samples(), PRIORITIES["portability"])["verdict"])

    def test_missing_is_marked_and_not_scored(self):
        result = compare({"a": {"ram": "8GB", "price": "$500"}, "b": {"ram": "16GB"}}, {"ram": 1, "price": 5})
        self.assertEqual(result["products"]["b"]["price"], MISSING)
        self.assertEqual(result["scores"], {"a": 50.0, "b": 100.0})

    def test_incompatible_units_are_not_compared(self):
        result = compare({"a": {"battery": "60Wh", "price": "$500"},
                          "b": {"battery": "5000mAh", "price": "₹500"}}, {"battery": 1, "price": 1})
        self.assertEqual(result["scores"], {})
        self.assertIn("No recommendation", result["verdict"])

    def test_conflicting_input(self):
        specs, warnings = parse_text("RAM: 8GB\nMemory: 16GB\nColour: red\nPrice: N/A")
        self.assertEqual(specs, {})
        self.assertEqual(len(warnings), 2)

    def test_two_drives_are_both_kept(self):
        for text in ("SSD: 512GB\nHDD: 1TB", "Storage: 512GB SSD; 1TB HDD"):
            stored = parse_text(text)[0]["storage"]
            self.assertIn("512GB", stored)
            self.assertIn("1TB", stored)
            self.assertIsNone(normalize("storage", stored))

    def test_small_weights_are_not_rounded_away(self):
        self.assertLess(normalize("weight", "0.3 g")[0], normalize("weight", "0.4 g")[0])

    def test_product_count(self):
        with self.assertRaises(ValueError):
            compare({"a": {}}, {})

    def test_ambiguous_numbers_are_unreadable(self):
        for raw in ("€1,50", "€999,99", "€1.299"):
            self.assertIsNone(normalize("price", raw), raw)
        for raw in ("4,5Wh", "5.000mAh"):
            self.assertIsNone(normalize("battery", raw), raw)
        self.assertEqual(normalize("price", "$1,299.50"), (1299.5, "USD"))
        self.assertEqual(normalize("battery", "5,000 mAh"), (5000, "mAh"))

    def test_llm_cannot_invent_values(self):
        source = "It has 16GB of memory."
        invented = {"ram": {"value": "6GB", "quote": source}, "price": {"value": "$999", "quote": "$999"}}
        specs, warnings = extract(source, fake_client(invented))
        self.assertEqual((specs, len(warnings)), ({}, 2))
        real = {"ram": {"value": "16GB", "quote": "16GB of memory"}}
        self.assertEqual(extract(source, fake_client(real))[0], {"ram": "16GB"})

    def test_llm_cannot_move_value_to_another_field(self):
        source = "Storage: 512GB. RAM: not provided."
        for quote in ("Storage: 512GB", source, "512GB. RAM"):
            reply = {"ram": {"value": "512GB", "quote": quote}}
            self.assertEqual(extract(source, fake_client(reply))[0], {}, quote)

    def test_exports(self):
        result = compare(samples(), PRIORITIES["general"])
        self.assertEqual(json.loads(to_json(result)), result)
        self.assertIn("| Specification |", to_markdown(result))


if __name__ == "__main__":
    unittest.main()
