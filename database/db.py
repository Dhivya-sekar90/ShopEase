"""SQLite connection helpers. All queries use ? placeholders."""
import os
import sqlite3

from flask import current_app, g
from werkzeug.security import generate_password_hash

from database.seed import CATEGORIES, PRODUCTS


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"], timeout=10)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def query(sql, params=(), one=False):
    cursor = get_db().execute(sql, params)
    return cursor.fetchone() if one else cursor.fetchall()


def execute(sql, params=()):
    """Run a single write statement and commit it."""
    db = get_db()
    with db:
        return db.execute(sql, params)


def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    """Create missing tables and seed initial data. Safe to run on every start."""
    os.makedirs(os.path.dirname(current_app.config["DATABASE"]), exist_ok=True)
    db = get_db()
    schema = os.path.join(os.path.dirname(__file__), "schema.sql")
    with open(schema, encoding="utf-8") as fh:
        db.executescript(fh.read())

    # Add discount support to existing databases without losing product data.
    columns = {
        row["name"]
        for row in db.execute("PRAGMA table_info(products)").fetchall()
    }
    if "discount_percent" not in columns:
        db.execute(
            "ALTER TABLE products ADD COLUMN discount_percent INTEGER NOT NULL DEFAULT 0"
        )

    coupon_columns = {row["name"] for row in db.execute("PRAGMA table_info(coupons)").fetchall()}
    if "expires_at" not in coupon_columns:
        db.execute("ALTER TABLE coupons ADD COLUMN expires_at TEXT")
    if "usage_limit" not in coupon_columns:
        db.execute("ALTER TABLE coupons ADD COLUMN usage_limit INTEGER")
    if "usage_count" not in coupon_columns:
        db.execute("ALTER TABLE coupons ADD COLUMN usage_count INTEGER NOT NULL DEFAULT 0")

    review_columns = {row["name"] for row in db.execute("PRAGMA table_info(product_reviews)").fetchall()}
    if "is_visible" not in review_columns:
        db.execute("ALTER TABLE product_reviews ADD COLUMN is_visible INTEGER NOT NULL DEFAULT 1")

    order_columns = {row["name"] for row in db.execute("PRAGMA table_info(orders)").fetchall()}
    if "coupon_code" not in order_columns:
        db.execute("ALTER TABLE orders ADD COLUMN coupon_code TEXT")
    if "discount" not in order_columns:
        db.execute("ALTER TABLE orders ADD COLUMN discount INTEGER NOT NULL DEFAULT 0")

    # One checkout page can create only one order.
    if "checkout_token" not in order_columns:
        db.execute("ALTER TABLE orders ADD COLUMN checkout_token TEXT")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_checkout_token "
               "ON orders(user_id, checkout_token)")

    db.execute("""
        CREATE TABLE IF NOT EXISTS product_stock_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
            admin_user_id INTEGER NOT NULL REFERENCES users(id),
            previous_stock INTEGER NOT NULL CHECK (previous_stock >= 0),
            new_stock INTEGER NOT NULL CHECK (new_stock >= 0),
            created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
        )
    """)
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_product_stock_history_product "
        "ON product_stock_history(product_id, id DESC)"
    )

    db.execute("""
        CREATE TABLE IF NOT EXISTS login_attempts (
            key TEXT PRIMARY KEY,
            attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
            window_started REAL NOT NULL,
            blocked_until REAL
        )
    """)

    with db:
        if not db.execute("SELECT 1 FROM users WHERE role = 'admin'").fetchone():
            db.execute(
                "INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, 'admin')",
                (
                    "Store Admin",
                    current_app.config["ADMIN_EMAIL"].lower(),
                    generate_password_hash(current_app.config["ADMIN_PASSWORD"]),
                ),
            )
        if not db.execute("SELECT 1 FROM categories").fetchone():
            db.executemany("INSERT INTO categories (name) VALUES (?)", [(c,) for c in CATEGORIES])
            ids = {row["name"]: row["id"] for row in db.execute("SELECT id, name FROM categories")}
            db.executemany(
                "INSERT INTO products (category_id, name, description, price, stock, image) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                [
                    (ids[category], name, description, rupees * 100, stock, image)
                    for category, name, description, rupees, stock, image in PRODUCTS
                ],
            )


def init_app(app):
    app.teardown_appcontext(close_db)
