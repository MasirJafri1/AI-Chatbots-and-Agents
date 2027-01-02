"""Read-only structured inventory tools with Pydantic argument validation."""
from __future__ import annotations

from contextlib import closing
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel, Field, ValidationError, field_validator

from db import DEFAULT_DB_PATH, get_readonly_connection


def _clean_text(value: str, field_name: str, max_len: int = 100) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty")
    if len(cleaned) > max_len:
        raise ValueError(f"{field_name} must be at most {max_len} characters")
    return cleaned


class SearchProductArgs(BaseModel):
    """Arguments for searching products by name, SKU, or category."""

    query: str = Field(..., description="Product name, keyword, SKU, or category fragment.")
    limit: int = Field(default=10, ge=1, le=50, description="Maximum number of results to return.")

    @field_validator("query")
    @classmethod
    def validate_query(cls, value: str) -> str:
        return _clean_text(value, "query")


class GetStockQuantityArgs(BaseModel):
    """Arguments for retrieving stock quantity for a specific product."""

    product_name: str = Field(..., description="Product name or SKU to check stock for.")

    @field_validator("product_name")
    @classmethod
    def validate_product_name(cls, value: str) -> str:
        return _clean_text(value, "product_name")


class ListLowStockItemsArgs(BaseModel):
    """Arguments for listing products below a stock threshold."""

    threshold: int = Field(
        default=10,
        ge=0,
        le=10000,
        description="Return items with quantity strictly less than this threshold.",
    )
    category: str | None = Field(
        default=None,
        description="Optional category filter (e.g., Electronics, Furniture).",
    )

    @field_validator("category")
    @classmethod
    def validate_category(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_text(value, "category")


class GetCategorySummaryArgs(BaseModel):
    """Arguments for retrieving category-level inventory summary and products."""

    category: str | None = Field(
        default=None,
        description="Optional category name. Omit to summarize all categories.",
    )

    @field_validator("category")
    @classmethod
    def validate_category(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_text(value, "category")


class GetInventoryValueArgs(BaseModel):
    """Arguments for computing total inventory value."""

    category: str | None = Field(
        default=None,
        description="Optional category name to scope the valuation.",
    )

    @field_validator("category")
    @classmethod
    def validate_category(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_text(value, "category")


def _row_to_product(row: Any) -> dict[str, Any]:
    return {
        "sku": row["sku"],
        "name": row["name"],
        "category": row["category"],
        "quantity": int(row["quantity"]),
        "unit_price": round(float(row["unit_price"]), 2),
        "reorder_level": int(row["reorder_level"]),
        "location": row["location"],
        "line_value": round(int(row["quantity"]) * float(row["unit_price"]), 2),
    }


def search_product(
    query: str,
    limit: int = 10,
    db_path: Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Search for products matching a name, SKU, or category."""
    args = SearchProductArgs(query=query, limit=limit)
    pattern = f"%{args.query}%"
    with closing(get_readonly_connection(db_path)) as conn:
        rows = conn.execute(
            """
            SELECT sku, name, category, quantity, unit_price, reorder_level, location
            FROM products
            WHERE LOWER(name) LIKE LOWER(?)
               OR LOWER(sku) LIKE LOWER(?)
               OR LOWER(category) LIKE LOWER(?)
            ORDER BY name ASC
            LIMIT ?
            """,
            (pattern, pattern, pattern, args.limit),
        ).fetchall()
    products = [_row_to_product(row) for row in rows]
    return {
        "status": "ok" if products else "not_found",
        "query": args.query,
        "count": len(products),
        "products": products,
    }


def get_stock_quantity(
    product_name: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Get current available stock quantity for matching product(s)."""
    args = GetStockQuantityArgs(product_name=product_name)
    with closing(get_readonly_connection(db_path)) as conn:
        exact_rows = conn.execute(
            """
            SELECT sku, name, category, quantity, unit_price, reorder_level, location
            FROM products
            WHERE LOWER(name) = LOWER(?) OR LOWER(sku) = LOWER(?)
            ORDER BY name ASC
            """,
            (args.product_name, args.product_name),
        ).fetchall()
        rows = exact_rows
        if not rows:
            pattern = f"%{args.product_name}%"
            rows = conn.execute(
                """
                SELECT sku, name, category, quantity, unit_price, reorder_level, location
                FROM products
                WHERE LOWER(name) LIKE LOWER(?) OR LOWER(sku) LIKE LOWER(?)
                ORDER BY name ASC
                """,
                (pattern, pattern),
            ).fetchall()

    matches = [
        {
            "sku": row["sku"],
            "name": row["name"],
            "category": row["category"],
            "quantity": int(row["quantity"]),
            "location": row["location"],
            "in_stock": int(row["quantity"]) > 0,
        }
        for row in rows
    ]
    total_quantity = sum(item["quantity"] for item in matches)
    return {
        "status": "ok" if matches else "not_found",
        "product_name": args.product_name,
        "total_quantity": total_quantity,
        "count": len(matches),
        "matches": matches,
    }


def list_low_stock_items(
    threshold: int = 10,
    category: str | None = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """List products with stock strictly below ``threshold`` units."""
    args = ListLowStockItemsArgs(threshold=threshold, category=category)
    with closing(get_readonly_connection(db_path)) as conn:
        if args.category:
            exists = conn.execute(
                "SELECT 1 FROM products WHERE LOWER(category) = LOWER(?) LIMIT 1",
                (args.category,),
            ).fetchone()
            if exists is None:
                return {
                    "status": "not_found", "threshold": args.threshold,
                    "category": args.category, "count": 0, "items": [],
                }
            rows = conn.execute(
                """
                SELECT sku, name, category, quantity, unit_price, reorder_level, location
                FROM products
                WHERE quantity < ? AND LOWER(category) = LOWER(?)
                ORDER BY quantity ASC, name ASC
                """,
                (args.threshold, args.category),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT sku, name, category, quantity, unit_price, reorder_level, location
                FROM products
                WHERE quantity < ?
                ORDER BY quantity ASC, name ASC
                """,
                (args.threshold,),
            ).fetchall()
    items = [_row_to_product(row) for row in rows]
    return {
        "status": "ok",
        "threshold": args.threshold,
        "category": args.category,
        "count": len(items),
        "items": items,
    }


def get_category_summary(
    category: str | None = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Summarize inventory by category and optionally list products in a category."""
    args = GetCategorySummaryArgs(category=category)
    with closing(get_readonly_connection(db_path)) as conn:
        if args.category:
            summary_rows = conn.execute(
                """
                SELECT
                    category,
                    COUNT(*) AS product_count,
                    COALESCE(SUM(quantity), 0) AS total_units,
                    COALESCE(SUM(quantity * unit_price), 0.0) AS total_value,
                    SUM(CASE WHEN quantity < reorder_level THEN 1 ELSE 0 END) AS low_stock_count
                FROM products
                WHERE LOWER(category) = LOWER(?)
                GROUP BY category
                """,
                (args.category,),
            ).fetchall()
            product_rows = conn.execute(
                """
                SELECT sku, name, category, quantity, unit_price, reorder_level, location
                FROM products
                WHERE LOWER(category) = LOWER(?)
                ORDER BY name ASC
                """,
                (args.category,),
            ).fetchall()
        else:
            summary_rows = conn.execute(
                """
                SELECT
                    category,
                    COUNT(*) AS product_count,
                    COALESCE(SUM(quantity), 0) AS total_units,
                    COALESCE(SUM(quantity * unit_price), 0.0) AS total_value,
                    SUM(CASE WHEN quantity < reorder_level THEN 1 ELSE 0 END) AS low_stock_count
                FROM products
                GROUP BY category
                ORDER BY category ASC
                """
            ).fetchall()
            product_rows = []

    categories = [
        {
            "category": row["category"],
            "product_count": int(row["product_count"]),
            "total_units": int(row["total_units"]),
            "total_value": round(float(row["total_value"]), 2),
            "low_stock_count": int(row["low_stock_count"]),
        }
        for row in summary_rows
    ]
    products = [_row_to_product(row) for row in product_rows]
    if args.category and not categories:
        return {
            "status": "not_found",
            "category": args.category,
            "categories": [],
            "products": [],
        }
    return {
        "status": "ok",
        "category": args.category,
        "categories": categories,
        "products": products,
    }


def get_inventory_value(
    category: str | None = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Compute total inventory valuation (and per-category breakdown)."""
    args = GetInventoryValueArgs(category=category)
    with closing(get_readonly_connection(db_path)) as conn:
        if args.category:
            rows = conn.execute(
                """
                SELECT
                    category,
                    COUNT(*) AS sku_count,
                    COALESCE(SUM(quantity), 0) AS total_units,
                    COALESCE(SUM(quantity * unit_price), 0.0) AS total_value
                FROM products
                WHERE LOWER(category) = LOWER(?)
                GROUP BY category
                """,
                (args.category,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT
                    category,
                    COUNT(*) AS sku_count,
                    COALESCE(SUM(quantity), 0) AS total_units,
                    COALESCE(SUM(quantity * unit_price), 0.0) AS total_value
                FROM products
                GROUP BY category
                ORDER BY total_value DESC, category ASC
                """
            ).fetchall()

    if args.category and not rows:
        return {
            "status": "not_found",
            "category": args.category,
            "sku_count": 0,
            "total_units": 0,
            "total_value": 0.0,
            "breakdown": [],
        }

    breakdown = [
        {
            "category": row["category"],
            "sku_count": int(row["sku_count"]),
            "total_units": int(row["total_units"]),
            "total_value": round(float(row["total_value"]), 2),
        }
        for row in rows
    ]
    return {
        "status": "ok",
        "category": args.category,
        "sku_count": sum(item["sku_count"] for item in breakdown),
        "total_units": sum(item["total_units"] for item in breakdown),
        "total_value": round(sum(item["total_value"] for item in breakdown), 2),
        "breakdown": breakdown,
    }


ToolSpec = tuple[Callable[..., dict[str, Any]], type[BaseModel], str]

TOOL_REGISTRY: dict[str, ToolSpec] = {
    "search_product": (
        search_product,
        SearchProductArgs,
        "Search inventory products by name, SKU, or category keyword.",
    ),
    "get_stock_quantity": (
        get_stock_quantity,
        GetStockQuantityArgs,
        "Get current available stock quantity for a product name or SKU.",
    ),
    "list_low_stock_items": (
        list_low_stock_items,
        ListLowStockItemsArgs,
        "List products whose available quantity is strictly below a threshold.",
    ),
    "get_category_summary": (
        get_category_summary,
        GetCategorySummaryArgs,
        "Get summary metrics by category, and list products when a category is specified.",
    ),
    "get_inventory_value": (
        get_inventory_value,
        GetInventoryValueArgs,
        "Calculate total inventory monetary value, optionally filtered by category.",
    ),
}


def get_openai_tool_specs() -> list[dict[str, Any]]:
    """Build OpenAI function-calling tool definitions from the tool registry."""
    specs: list[dict[str, Any]] = []
    for name, (_, schema_cls, description) in TOOL_REGISTRY.items():
        schema = schema_cls.model_json_schema()
        schema.pop("title", None)
        specs.append(
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": description,
                    "parameters": schema,
                },
            }
        )
    return specs


def execute_tool(
    name: str,
    arguments: dict[str, Any] | None,
    db_path: Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Validate arguments and execute a registered read-only inventory tool."""
    if name not in TOOL_REGISTRY:
        return {
            "status": "error",
            "error": f"Unknown or disallowed tool '{name}'. Only read-only inventory tools are permitted.",
        }
    func, schema_cls, _ = TOOL_REGISTRY[name]
    try:
        validated = schema_cls.model_validate(arguments or {})
    except ValidationError as exc:
        return {
            "status": "error",
            "error": f"Invalid arguments for '{name}': {exc.errors()[0]['msg']}",
        }
    return func(**validated.model_dump(), db_path=db_path)
