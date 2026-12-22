import sqlite3
from pathlib import Path
from typing import Iterator

DB_PATH = Path("data/quality_gate.db")


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def get_db() -> Iterator[sqlite3.Connection]:
    conn = get_connection()
    try:
        yield conn
    finally:
        conn.close()


def init_db() -> None:
    conn = get_connection()
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'USER',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sku TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            price INTEGER NOT NULL,
            stock INTEGER NOT NULL CHECK(stock >= 0)
        );

        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_no TEXT UNIQUE NOT NULL,
            user_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            quantity INTEGER NOT NULL,
            total_amount INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'PAID',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (product_id) REFERENCES products(id)
        );

        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_no TEXT NOT NULL,
            amount INTEGER NOT NULL,
            method TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'SUCCESS',
            paid_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_type TEXT NOT NULL,
            detail TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        """
    )

    # Seed default users (admin & qa user)
    existing_users = cur.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if existing_users == 0:
        cur.executemany(
            "INSERT INTO users (email, name, password_hash, role) VALUES (?, ?, ?, ?)",
            [
                ("admin@qualitygate.io", "QA Admin", "hash_admin_1234", "ADMIN"),
                ("qa@qualitygate.io", "Seongsu Lim", "hash_qa_1234", "USER"),
            ],
        )

    # Seed default products
    existing_products = cur.execute("SELECT COUNT(*) FROM products").fetchone()[0]
    if existing_products == 0:
        cur.executemany(
            "INSERT INTO products (sku, name, category, price, stock) VALUES (?, ?, ?, ?, ?)",
            [
                ("SKU-KB-001", "Mechanical Keyboard Pro", "Gear", 139000, 25),
                ("SKU-MS-002", "Wireless Ergonomic Mouse", "Gear", 69000, 40),
                ("SKU-MN-003", "27-inch 4K IPS Monitor", "Display", 429000, 12),
                ("SKU-HB-004", "USB-C 8-in-1 Hub", "Accessory", 55000, 50),
                ("SKU-HD-005", "Noise Cancelling Headset", "Audio", 189000, 18),
            ],
        )

    conn.commit()
    conn.close()
