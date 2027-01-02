"""Synthetic SQLite inventory database setup and read-only connection helpers."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Iterable

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "data" / "inventory.db"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sku TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity >= 0),
    unit_price REAL NOT NULL CHECK (unit_price >= 0),
    reorder_level INTEGER NOT NULL DEFAULT 10 CHECK (reorder_level >= 0),
    location TEXT NOT NULL
);
"""

# Deterministic synthetic dataset for demonstration and offline testing.
DEFAULT_SEED_PRODUCTS: tuple[tuple[str, str, str, int, float, int, str], ...] = (
    ("ELEC-KB-01", "Mechanical Keyboard", "Electronics", 14, 89.99, 10, "Aisle A1"),
    ("ELEC-KB-02", "Wireless Keyboard", "Electronics", 6, 54.99, 10, "Aisle A1"),
    ("ELEC-MS-01", "Ergonomic Mouse", "Electronics", 25, 49.99, 10, "Aisle A2"),
    ("ELEC-MN-01", "27-inch 4K Monitor", "Electronics", 4, 349.00, 5, "Aisle A3"),
    ("ELEC-DK-01", "USB-C Docking Station", "Electronics", 9, 129.50, 10, "Aisle A2"),
    ("ELEC-HD-01", "Noise-Cancelling Headset", "Electronics", 0, 159.00, 5, "Aisle A4"),
    ("FURN-DK-01", "Standing Desk Converter", "Furniture", 7, 219.00, 5, "Aisle B1"),
    ("FURN-CH-01", "Mesh Office Chair", "Furniture", 3, 299.00, 5, "Aisle B2"),
    ("FURN-MA-01", "Monitor Arm", "Furniture", 12, 79.00, 8, "Aisle B1"),
    ("OFFC-PP-01", "A4 Printer Paper (Ream)", "Office Supplies", 45, 8.50, 20, "Aisle C1"),
    ("OFFC-WM-01", "Whiteboard Markers (12-Pack)", "Office Supplies", 18, 12.00, 10, "Aisle C2"),
    ("OFFC-GP-01", "Gel Pens (24-Pack)", "Office Supplies", 8, 14.50, 10, "Aisle C2"),
    ("NETW-RT-01", "Wi-Fi 6 Router", "Networking", 5, 149.00, 6, "Aisle D1"),
    ("NETW-CB-01", "Cat6 Ethernet Cable (10ft)", "Networking", 32, 9.99, 15, "Aisle D2"),
    ("STOR-SS-01", "1TB NVMe External SSD", "Storage", 11, 109.99, 8, "Aisle E1"),
    ("STOR-FD-01", "128GB USB Flash Drive", "Storage", 2, 19.99, 10, "Aisle E2"),
)


def seed_connection(
    conn: sqlite3.Connection,
    products: Iterable[tuple[str, str, str, int, float, int, str]] = DEFAULT_SEED_PRODUCTS,
    reset: bool = False,
) -> None:
    """Create the products table and populate synthetic rows."""
    conn.execute(SCHEMA_SQL)
    if reset:
        conn.execute("DELETE FROM products")
    existing = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
    if existing == 0:
        conn.executemany(
            """
            INSERT INTO products (sku, name, category, quantity, unit_price, reorder_level, location)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            list(products),
        )
    conn.commit()


def ensure_database(
    db_path: Path = DEFAULT_DB_PATH,
    reset: bool = False,
) -> Path:
    """Ensure the synthetic SQLite inventory database exists and is seeded."""
    resolved = Path(db_path).resolve()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(resolved) as conn:
        seed_connection(conn, reset=reset)
    return resolved


def get_readonly_connection(db_path: Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Open the SQLite database in strict read-only mode.

    Uses SQLite URI ``mode=ro`` and ``PRAGMA query_only = ON`` so any write
    attempt raises ``sqlite3.OperationalError``.
    """
    resolved = Path(db_path).resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"Inventory database not found: {resolved}")
    conn = sqlite3.connect(f"{resolved.as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    return conn
