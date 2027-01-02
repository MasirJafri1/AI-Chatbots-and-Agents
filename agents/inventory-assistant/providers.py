"""LLM providers for tool-calling inventory queries (offline mock + OpenAI)."""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Any

import requests

from guardrails import is_write_or_mutation_request


@dataclass(frozen=True)
class ToolCallRequest:
    """A single tool invocation requested by a model."""

    id: str
    name: str
    arguments: dict[str, Any]
    argument_error: str | None = None


@dataclass(frozen=True)
class ProviderResponse:
    """Normalized provider output for one reasoning step."""

    content: str = ""
    tool_calls: list[ToolCallRequest] = field(default_factory=list)


class BaseToolCallingProvider:
    """Interface for providers that select tools or produce grounded answers."""

    def next_step(
        self,
        messages: list[dict[str, Any]],
        tool_specs: list[dict[str, Any]],
    ) -> ProviderResponse:
        raise NotImplementedError


_KNOWN_CATEGORIES: tuple[str, ...] = (
    "Electronics",
    "Furniture",
    "Office Supplies",
    "Networking",
    "Storage",
)

_CATEGORY_ALIASES: dict[str, str] = {
    "electronics": "Electronics",
    "electronic": "Electronics",
    "furniture": "Furniture",
    "office supplies": "Office Supplies",
    "office supply": "Office Supplies",
    "office": "Office Supplies",
    "networking": "Networking",
    "network": "Networking",
    "storage": "Storage",
}


_IGNORED_CATEGORY_PHRASES: frozenset[str] = frozenset(
    {
        "all",
        "all categories",
        "all category",
        "everything",
        "inventory",
        "the inventory",
        "stock",
        "the stock",
        "store",
        "the store",
        "warehouse",
        "the warehouse",
        "total",
        "all items",
        "all products",
    }
)


def _explicit_category(text: str) -> str | None:
    """Extract a requested category before looking for known aliases."""
    cleaned = re.sub(
        r"\s+(?:in alphabetical order|alphabetically|sorted by .+?|please)\s*[?!.]*$",
        "", text.strip(), flags=re.IGNORECASE,
    ).rstrip("?!.")
    patterns = (
        r"\b(?:for|in|of|under)\s+(?:the\s+)?(.+?)\s+category\b",
        r"\b(?:value|worth|valuation|summary|items|products)\s+(?:for|in|of)\s+(?:the\s+)?(.+)$",
        r"\bcategory(?:\s*:\s*|\s+(?:named\s+|called\s+|is\s+)?)(.+)$",
        r"\b(?:low[- ]stock|running low|(?:fewer|less) than [\w -]+|below [\w -]+)\s+(?:in|for)\s+(?:the\s+)?(.+)$",
    )
    for pattern in patterns:
        match = re.search(pattern, cleaned, re.IGNORECASE)
        if not match:
            continue
        candidate = re.sub(r"\s+category$", "", match.group(1), flags=re.IGNORECASE)
        candidate = re.split(r"\s+(?:have|with|having)\s+(?:fewer|less|below|under|low)\b", candidate, maxsplit=1, flags=re.IGNORECASE)[0]
        candidate = candidate.strip(" \'\"")
        if candidate and candidate.lower() not in _IGNORED_CATEGORY_PHRASES:
            return _CATEGORY_ALIASES.get(candidate.lower(), candidate)
    return None


def _extract_category(text: str) -> str | None:
    explicit = _explicit_category(text)
    if explicit is not None:
        return explicit
    # Only recognize known names as free-standing scope in aggregate queries.
    lowered = text.lower().strip()
    if any(word in lowered for word in ("category", "categories", "summary", "value", "worth", "valuation", "low stock", "low-stock", "running low")):
        for alias, canonical in _CATEGORY_ALIASES.items():
            if re.search(rf"\b{re.escape(alias)}\b", lowered):
                return canonical
    return None


_ONES_AND_TEENS: dict[str, int] = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
}

_TENS: dict[str, int] = {
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}


def _parse_word_number(phrase: str) -> int | None:
    tokens = [tok for tok in re.split(r"[-\s]+", phrase.lower().strip()) if tok]
    if not tokens:
        return None

    total = 0
    current = 0
    consumed = 0
    for tok in tokens:
        if tok == "and" and consumed > 0:
            continue
        if tok in _ONES_AND_TEENS:
            current += _ONES_AND_TEENS[tok]
            consumed += 1
        elif tok in _TENS:
            current += _TENS[tok]
            consumed += 1
        elif tok == "hundred" and current > 0:
            current *= 100
            consumed += 1
        elif tok == "thousand" and (total + current) > 0:
            total += current * 1000
            current = 0
            consumed += 1
        else:
            break

    if consumed == 0:
        return None
    return total + current


def _extract_threshold(text: str, default: int = 10) -> int:
    match = re.search(
        r"\b(?:fewer\s+than|less\s+than|below|under)\s+(\d+|[a-z-]+(?:\s+[a-z-]+){0,3})\b",
        text,
        re.IGNORECASE,
    )
    if match:
        token = match.group(1).strip()
        if token.isdigit():
            return int(token)
        parsed = _parse_word_number(token)
        if parsed is not None:
            return parsed
    num_match = re.search(r"\b(\d+)\b", text)
    if num_match:
        return int(num_match.group(1))
    return default


def _extract_product_phrase(text: str) -> str:
    cleaned = re.sub(r"[?!.]+$", "", text.strip())
    cleaned = re.sub(r"^\s*(?:please\s+|(?:could|can|would) you\s+)", "", cleaned, flags=re.IGNORECASE)
    patterns = (
        r"how\s+many\s+(.+?)\s+(?:are|do\s+we\s+have|is)\b",
        r"(?:stock|quantity|availability)\s+(?:of|for)\s+(.+)$",
        r"(?:search|find|lookup|look\s+up|check)\s+(?:for\s+)?(.+)$",
        r"(?:do\s+(?:we|you)\s+have|show\s+me|list)\s+(?:any\s+)?(.+)$",
        r"^(.+?)\s+(?:stock|quantity|availability)(?:\s+please)?$",
    )
    for pat in patterns:
        match = re.search(pat, cleaned, re.IGNORECASE)
        if match:
            candidate = match.group(1).strip()
            candidate = re.sub(
                r"\s+(?:currently\s+available|available|in\s+stock|right\s+now|please|products?|items?|units?)\s*$",
                "", candidate, flags=re.IGNORECASE,
            ).strip()
            candidate = re.sub(r"^(?:the|any)\s+", "", candidate, flags=re.IGNORECASE)
            if candidate:
                return _singularize(candidate)
    return _singularize(cleaned)


def _singularize(phrase: str) -> str:
    words = phrase.split()
    if not words:
        return phrase
    last = words[-1]
    if last.lower() == "mice":
        words[-1] = "mouse"
    elif len(last) > 3 and last.lower().endswith("s") and not last.lower().endswith(("ss", "us")):
        words[-1] = last[:-1]
    return " ".join(words)


class OfflineMockProvider(BaseToolCallingProvider):
    """Deterministic offline tool-calling simulator requiring no API keys."""

    def next_step(
        self,
        messages: list[dict[str, Any]],
        tool_specs: list[dict[str, Any]],
    ) -> ProviderResponse:
        del tool_specs
        last_tool_msg = next(
            (m for m in reversed(messages) if m.get("role") == "tool"),
            None,
        )
        if last_tool_msg is not None:
            tool_name = last_tool_msg.get("name", "")
            payload = json.loads(last_tool_msg.get("content", "{}"))
            return ProviderResponse(content=format_tool_answer(tool_name, payload))

        user_msg = next(
            (m.get("content", "") for m in reversed(messages) if m.get("role") == "user"),
            "",
        )
        blocked, reason = is_write_or_mutation_request(user_msg)
        if blocked and reason:
            return ProviderResponse(content=reason)

        tool_call = self._select_tool(user_msg)
        if tool_call is None:
            return ProviderResponse(
                content=(
                    "I am a read-only inventory assistant. I can help you search products, "
                    "check stock quantities, list low-stock items, summarize categories, or "
                    "calculate total inventory value."
                )
            )
        return ProviderResponse(tool_calls=[tool_call])

    def _select_tool(self, query: str) -> ToolCallRequest | None:
        lowered = query.lower().strip()
        if not lowered:
            return None

        category = _extract_category(query)

        if any(kw in lowered for kw in ("value", "worth", "valuation", "total cost")):
            args: dict[str, Any] = {}
            if category:
                args["category"] = category
            return ToolCallRequest(id="mock_call_1", name="get_inventory_value", arguments=args)

        if any(
            kw in lowered
            for kw in ("low stock", "low-stock", "fewer than", "less than", "below", "under", "running low")
        ):
            threshold = _extract_threshold(lowered, default=10)
            args = {"threshold": threshold}
            if category:
                args["category"] = category
            return ToolCallRequest(id="mock_call_1", name="list_low_stock_items", arguments=args)

        if "category" in lowered or "categories" in lowered or "summary" in lowered or (category is not None and re.search(r"\b(?:items|products)\s+(?:in|for|of)\b", lowered)):
            args = {"category": category} if category else {}
            return ToolCallRequest(id="mock_call_1", name="get_category_summary", arguments=args)

        if any(kw in lowered for kw in ("how many", "quantity", "stock", "available", "in stock")):
            phrase = _extract_product_phrase(query)
            return ToolCallRequest(
                id="mock_call_1",
                name="get_stock_quantity",
                arguments={"product_name": phrase},
            )

        if any(kw in lowered for kw in ("search", "find", "show", "list", "do you have", "lookup", "look up")):
            if category:
                return ToolCallRequest(
                    id="mock_call_1",
                    name="get_category_summary",
                    arguments={"category": category},
                )
            phrase = _extract_product_phrase(query)
            return ToolCallRequest(
                id="mock_call_1",
                name="search_product",
                arguments={"query": phrase, "limit": 10},
            )

        return None

def format_tool_answer(tool_name: str, data: dict[str, Any]) -> str:
    if data.get("status") == "error":
        return f"Could not complete the query: {data.get('error', 'Unknown error')}."

    if tool_name == "get_stock_quantity":
        if data.get("status") == "not_found" or not data.get("matches"):
            return (
                f"No product matching '{data.get('product_name', '')}' was found in the inventory database."
            )
        matches = data["matches"]
        total = data["total_quantity"]
        details = "; ".join(
            f"{m['name']} ({m['sku']}): {m['quantity']} units at {m['location']}"
            for m in matches
        )
        return f"Total available for '{data['product_name']}': {total} units. Breakdown: {details}."

    if tool_name == "list_low_stock_items":
        if data.get("status") == "not_found":
            return f"No inventory records found for category '{data.get('category', '')}'."
        items = data.get("items", [])
        scope = f" in category '{data['category']}'" if data.get("category") else ""
        threshold = data.get("threshold", 10)
        if not items:
            return f"No products have fewer than {threshold} units in stock{scope}."
        lines = [
            f"- {item['name']} ({item['sku']}, {item['category']}): {item['quantity']} units"
            for item in items
        ]
        return f"Products with fewer than {threshold} units{scope} ({len(items)} found):\n" + "\n".join(lines)

    if tool_name == "get_category_summary":
        if data.get("status") == "not_found":
            return f"No inventory records found for category '{data.get('category', '')}'."
        categories = data.get("categories", [])
        products = data.get("products", [])
        if data.get("category") and products:
            cat_info = categories[0]
            lines = [
                f"- {p['name']} ({p['sku']}): {p['quantity']} units @ ${p['unit_price']:.2f}"
                for p in products
            ]
            return (
                f"Category '{cat_info['category']}' has {cat_info['product_count']} products "
                f"({cat_info['total_units']} total units, total value ${cat_info['total_value']:,.2f}):\n"
                + "\n".join(lines)
            )
        lines = [
            f"- {c['category']}: {c['product_count']} SKUs, {c['total_units']} units, "
            f"${c['total_value']:,.2f} ({c['low_stock_count']} below reorder level)"
            for c in categories
        ]
        return "Inventory summary by category:\n" + "\n".join(lines)

    if tool_name == "get_inventory_value":
        if data.get("status") == "not_found":
            return f"No inventory records found for category '{data.get('category', '')}'."
        scope = f"category '{data['category']}'" if data.get("category") else "all categories"
        return (
            f"Total inventory value for {scope}: ${data['total_value']:,.2f} "
            f"across {data['total_units']} units ({data['sku_count']} SKUs)."
        )

    if tool_name == "search_product":
        products = data.get("products", [])
        if not products:
            return f"No products matching '{data.get('query', '')}' were found in the inventory database."
        lines = [
            f"- {p['name']} ({p['sku']}, {p['category']}): {p['quantity']} units @ ${p['unit_price']:.2f}"
            for p in products
        ]
        return f"Found {len(products)} matching product(s):\n" + "\n".join(lines)

    return json.dumps(data, indent=2)


class OpenAIToolCallingProvider(BaseToolCallingProvider):
    """OpenAI Chat Completions provider with native function calling."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        timeout: int = 30,
    ) -> None:
        self.api_key = (api_key or os.getenv("OPENAI_API_KEY", "")).strip()
        if not self.api_key:
            raise ValueError("OPENAI_API_KEY is required for OpenAIToolCallingProvider.")
        self.model = (model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")).strip()
        self.base_url = (base_url or os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")).rstrip("/")
        self.timeout = timeout

    def next_step(
        self,
        messages: list[dict[str, Any]],
        tool_specs: list[dict[str, Any]],
    ) -> ProviderResponse:
        response = requests.post(
            f"{self.base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": self.model,
                "messages": messages,
                "tools": tool_specs,
                "tool_choice": "auto",
                "temperature": 0,
            },
            timeout=self.timeout,
        )
        response.raise_for_status()
        data = response.json()
        message = data["choices"][0]["message"]
        raw_calls = message.get("tool_calls") or []
        parsed_calls: list[ToolCallRequest] = []
        for idx, call in enumerate(raw_calls, start=1):
            fn = call.get("function", {})
            raw_args = fn.get("arguments")
            arg_error: str | None = None
            if raw_args is None or (isinstance(raw_args, str) and not raw_args.strip()):
                args: dict[str, Any] = {}
            elif isinstance(raw_args, dict):
                args = dict(raw_args)
            elif isinstance(raw_args, str):
                try:
                    parsed = json.loads(raw_args)
                except json.JSONDecodeError as exc:
                    args = {}
                    arg_error = f"Invalid JSON arguments for '{fn.get('name', '')}': {exc.msg}"
                else:
                    if not isinstance(parsed, dict):
                        args = {}
                        arg_error = (
                            f"Invalid arguments for '{fn.get('name', '')}': "
                            "expected a JSON object."
                        )
                    else:
                        args = parsed
            else:
                args = {}
                arg_error = (
                    f"Invalid arguments for '{fn.get('name', '')}': "
                    "expected a JSON object."
                )
            parsed_calls.append(
                ToolCallRequest(
                    id=call.get("id") or f"call_{idx}",
                    name=fn.get("name", ""),
                    arguments=args,
                    argument_error=arg_error,
                )
            )
        return ProviderResponse(
            content=(message.get("content") or "").strip(),
            tool_calls=parsed_calls,
        )
