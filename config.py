"""Application configuration."""
import os
import secrets
from datetime import timedelta

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


def _load_secret_key():
    """Use SHOPEASE_SECRET_KEY if set, otherwise create a random key once and reuse it."""
    env_key = os.environ.get("SHOPEASE_SECRET_KEY")
    if env_key:
        return env_key
    key_file = os.path.join(BASE_DIR, "database", ".secret_key")
    if not os.path.exists(key_file):
        with open(key_file, "w", encoding="utf-8") as fh:
            fh.write(secrets.token_hex(32))
    with open(key_file, encoding="utf-8") as fh:
        return fh.read().strip()


class Config:
    SECRET_KEY = _load_secret_key()
    DATABASE = os.path.join(BASE_DIR, "database", "shopease.db")

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=4)
    MAX_CONTENT_LENGTH = 1 * 1024 * 1024

    # Default administrator, created only when no admin exists yet.
    ADMIN_EMAIL = os.environ.get("SHOPEASE_ADMIN_EMAIL", "admin@shopease.com")
    ADMIN_PASSWORD = os.environ.get("SHOPEASE_ADMIN_PASSWORD", "Admin@123")

    MAX_CART_QUANTITY = 10
    PRODUCTS_PER_PAGE = 12
