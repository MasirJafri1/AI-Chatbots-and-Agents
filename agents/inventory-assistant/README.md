# Inventory Assistant

A strictly read-only, tool-calling Inventory Management AI Agent backed by a local synthetic SQLite database. It answers natural-language questions about stock availability, low-stock items, category summaries, and total inventory valuation by grounding every response in actual database tool outputs.

## Architecture

- **`db.py`**: Creates and seeds a synthetic 16-item SQLite inventory dataset (`data/inventory.db`) on first run. All agent queries open the database using SQLite read-only URI mode (`?mode=ro`) and `PRAGMA query_only = ON`, preventing any writes at the database engine level.
- **`tools.py`**: Implements the five structured, Pydantic-validated read-only tools:
  1. `search_product(query, limit=10)` — Search products by name, SKU, or category keyword.
  2. `get_stock_quantity(product_name)` — Retrieve exact available unit counts and locations for matching products.
  3. `list_low_stock_items(threshold=10, category=None)` — List items with quantity strictly below `threshold`.
  4. `get_category_summary(category=None)` — Summarize product counts, units, value, and low-stock counts across categories (or list all products in a specific category).
  5. `get_inventory_value(category=None)` — Compute total inventory monetary value and per-category breakdown.
- **`guardrails.py`**: Rejects write/modification requests (e.g., add, update, delete, restock, order, purchase) and enforces per-turn step limits (`max_steps=6`) and repeated identical tool-call limits (`max_identical_calls=2`).
- **`providers.py`**: Provides `OfflineMockProvider` (deterministic tool selection and grounded formatting with zero API keys or network calls) and `OpenAIToolCallingProvider` (native Chat Completions function calling).
- **`agent.py` & `app.py`**: Coordinates the tool-calling loop and exposes a standalone CLI (interactive REPL or `--query` one-shot mode).

## Run locally

From the repository root, with Python 3.11 or newer:

```sh
cd agents/inventory-assistant
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

On Windows PowerShell, activate with `.venv\Scripts\Activate.ps1`.

### One-shot query mode

```sh
python app.py --query "How many keyboards are currently available?" --show-tools
```

### Optional OpenAI provider

By default, `app.py` uses `OfflineMockProvider` when `OPENAI_API_KEY` is unset. To use an OpenAI-compatible tool-calling model, copy `.env.example` to `.env`, set `OPENAI_API_KEY` to your API key in `.env` (or export `OPENAI_API_KEY` in your shell), and run:

```sh
cp .env.example .env
# Edit .env and set OPENAI_API_KEY=sk-...
python app.py --provider openai
```

## Example queries

- `How many keyboards are currently available?`
- `Which products have fewer than ten units?`
- `Show all products in the electronics category.`
- `What is the total inventory value?`
- `Search for monitor`
- `Add 50 keyboards to inventory` *(gracefully rejected as read-only)*

## Offline tests

From `agents/inventory-assistant`:

```sh
python ../../scripts/run_agent_tests.py
```

The test suite runs completely offline (zero network calls), verifying database seeding, strict read-only enforcement, argument validation, all five tools, tool selection, grounded response accuracy, unknown products, write-request rejection, tool-call loop limits, and mocked OpenAI API responses.
