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

    def test_product_count(self):
        with self.assertRaises(ValueError):
            compare({"a": {}}, {})

    def test_llm_cannot_invent_values(self):
        specs, warnings = extract("It has 16GB of memory.",
                                  fake_client({"ram": "6GB", "price": "$999"}))
        self.assertEqual(specs, {})
        self.assertEqual(len(warnings), 2)
        self.assertEqual(extract("It has 16GB of memory.", fake_client({"ram": "16GB"}))[0], {"ram": "16GB"})

    def test_exports(self):
        result = compare(samples(), PRIORITIES["general"])
        self.assertEqual(json.loads(to_json(result)), result)
        self.assertIn("| Specification |", to_markdown(result))


if __name__ == "__main__":
    unittest.main()
