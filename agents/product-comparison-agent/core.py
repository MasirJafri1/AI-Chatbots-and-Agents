"""Deterministic parsing, normalization, comparison and export. No network calls."""
import json
import re

LABELS = {"processor": "Processor", "gpu": "Graphics", "ram": "RAM", "storage": "Storage",
          "battery": "Battery", "weight": "Weight", "price": "Price"}
ALIASES = {"cpu": "processor", "processor": "processor", "gpu": "gpu", "graphics": "gpu",
           "ram": "ram", "memory": "ram", "storage": "storage", "ssd": "storage",
           "hdd": "storage", "battery": "battery", "battery capacity": "battery",
           "weight": "weight", "price": "price", "cost": "price"}
LOWER_IS_BETTER = {"weight", "price"}
PRIORITIES = {
    "programming": {"ram": 4, "storage": 2, "battery": 2, "weight": 1, "price": 1},
    "gaming": {"ram": 4, "storage": 3, "price": 2},
    "portability": {"weight": 5, "battery": 4, "price": 1},
    "general": {"price": 3, "battery": 2, "ram": 2, "storage": 2, "weight": 1},
}
MISSING = "Not provided"
# Plain digits, 1,299 or 1,20,000. At most two decimals, so 1.299 and 1,50 are rejected as ambiguous.
AMOUNT = r"((?:[1-9]\d{0,2}(?:,\d{3})+|[1-9]\d?(?:,\d{2})*,\d{3}|\d+)(?:\.\d{1,2})?)"
NUMBER = r"(\d+(?:\.\d+)?)"
CURRENCIES = {"₹": "INR", "rs": "INR", "inr": "INR", "$": "USD", "usd": "USD",
              "€": "EUR", "eur": "EUR", "£": "GBP", "gbp": "GBP"}


def normalize(field, raw):
    """Return (value, unit), or None when the text cannot be compared safely."""
    text = raw.strip().lower()
    if field in ("ram", "storage"):
        m = re.fullmatch(NUMBER + r"\s*(gb|tb)(?:\s+(?:ssd|hdd|nvme|ram|ddr\d\w*|lpddr\d\w*))*", text)
        return (float(m[1]) * (1000 if m[2] == "tb" else 1), "GB") if m else None
    if field == "battery":
        m = re.fullmatch(AMOUNT + r"\s*(wh|mah)", text)
        return (float(m[1].replace(",", "")), "Wh" if m[2] == "wh" else "mAh") if m else None
    if field == "weight":
        m = re.fullmatch(NUMBER + r"\s*(kg|g|lbs?)", text)
        if not m:
            return None
        factor = {"kg": 1000, "g": 1}.get(m[2], 453.59237)
        return (float(m[1]) * factor / 1000, "kg")
    if field == "price":
        m = re.fullmatch(r"(₹|\$|€|£|rs\.?|inr|usd|eur|gbp)\s*" + AMOUNT, text)
        if not m:
            return None
        return (float(m[2].replace(",", "")), CURRENCIES[m[1].rstrip(".")])
    return None


def parse_text(text):
    """Parse 'Field: value' lines. Returns ({field: raw}, warnings)."""
    specs, keys, conflicts, warnings = {}, {}, set(), []
    previous = None
    for line in re.split(r"[\n;]", text):
        if not line.strip():
            continue
        key, sep, value = line.partition(":")
        key = key.strip(" -*\t").lower()
        field = ALIASES.get(key)
        value = value.strip()
        # "Storage: 512GB SSD; 1TB HDD": the second drive has no label of its own.
        if not sep and previous == "storage" and re.fullmatch(NUMBER + r"\s*(gb|tb)\s+(ssd|hdd|nvme)", line.strip(), re.I):
            specs["storage"] += f" + {line.strip()}"
            continue
        previous = field if sep else None
        if not sep or not field:
            warnings.append(f"Ignored line: {line.strip()}")
        elif value.lower() not in ("", "n/a", "na", "unknown", "-"):
            if field in specs and specs[field].lower() != value.lower():
                if field == "storage" and keys[field] != key and {keys[field], key} <= {"ssd", "hdd"}:
                    value = f"{specs[field]} + {value}"  # two separate drives
                else:
                    conflicts.add(field)
            specs[field], keys[field] = value, key
    for field in sorted(conflicts):
        del specs[field]
        warnings.append(f"Conflicting values for {LABELS[field]}; treated as not provided.")
    return specs, warnings


def compare(products, weights):
    """products: {name: {field: raw}}; weights: {field: non-negative number}."""
    if not 2 <= len(products) <= 5:
        raise ValueError("Provide between two and five products.")
    names = list(products)
    scores = dict.fromkeys(names, 0.0)
    advantages = {n: [] for n in names}
    disadvantages = {n: [] for n in names}
    notes, used = [], 0
    for field, label in LABELS.items():
        raws = {n: products[n].get(field) for n in names}
        if field in ("processor", "gpu"):
            if any(raws.values()):
                notes.append(f"{label} is listed but not ranked: a model name alone is not a benchmark.")
            continue
        parsed = {n: normalize(field, r) for n, r in raws.items() if r}
        problem = None
        if len(parsed) < len(names):
            problem = "missing for at least one product"
        elif any(v is None for v in parsed.values()):
            problem = "unreadable or unsupported value"
        elif len({v[1] for v in parsed.values()}) > 1:
            problem = "different units or currencies"
        if problem:
            notes.append(f"{label} not compared: {problem}.")
            continue
        values = {n: v[0] for n, v in parsed.items()}
        low, high = min(values.values()), max(values.values())
        weight = weights.get(field, 0)
        if weight:
            used += weight
            for n in names:
                if low == high:
                    ratio = 1.0
                elif field in LOWER_IS_BETTER:
                    ratio = low / values[n] if values[n] else 1.0
                else:
                    ratio = values[n] / high
                scores[n] += weight * ratio
        if low != high:
            best, worst = (low, high) if field in LOWER_IS_BETTER else (high, low)
            for n in names:
                if values[n] == best:
                    advantages[n].append(f"Best {label.lower()} ({raws[n]})")
                elif values[n] == worst:
                    disadvantages[n].append(f"Weakest {label.lower()} ({raws[n]})")
    scores = {n: round(100 * s / used, 1) for n, s in scores.items()} if used else {}
    leaders = [n for n in scores if scores[n] == max(scores.values())]
    if not used:
        verdict = "No recommendation: no prioritized specification is comparable across all products."
    elif len(leaders) > 1:
        verdict = f"Tie between {', '.join(leaders)} on the comparable priorities."
    else:
        verdict = f"{leaders[0]} ranks highest on the comparable priorities."
    return {"products": {n: {f: products[n].get(f, MISSING) for f in LABELS} for n in names},
            "scores": scores, "advantages": advantages, "disadvantages": disadvantages,
            "notes": notes, "verdict": verdict}


def table_rows(result):
    return [{"Specification": label, **{n: s[f] for n, s in result["products"].items()}}
            for f, label in LABELS.items()]


def to_json(result):
    return json.dumps(result, indent=2, ensure_ascii=False)


def to_markdown(result):
    def cell(text):
        return str(text).replace("|", "\\|").replace("\n", " ")

    names = list(result["products"])
    lines = ["# Product comparison", "",
             "| " + " | ".join(["Specification", *map(cell, names)]) + " |",
             "|" + "---|" * (len(names) + 1)]
    lines += ["| " + " | ".join(cell(v) for v in row.values()) + " |" for row in table_rows(result)]
    lines += ["", "## Verdict", "", result["verdict"]]
    for n in names:
        lines += ["", f"## {n}"]
        if n in result["scores"]:
            lines.append(f"- Score: {result['scores'][n]}/100")
        lines += [f"- Advantage: {a}" for a in result["advantages"][n]]
        lines += [f"- Disadvantage: {d}" for d in result["disadvantages"][n]]
    lines += ["", "## Notes", "", *[f"- {x}" for x in result["notes"]]]
    return "\n".join(lines) + "\n"
