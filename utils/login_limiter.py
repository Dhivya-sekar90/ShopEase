"""Persistent rate limiting for customer and administrator login endpoints."""
import hashlib
import time

from database.db import get_db, query

MAX_FAILED_ATTEMPTS = 5
WINDOW_SECONDS = 15 * 60
LOCKOUT_SECONDS = 15 * 60


def login_limit_key(endpoint, remote_addr):
    """Return a non-reversible key for one login endpoint and client address."""
    value = f"{endpoint}:{remote_addr or 'unknown'}"
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def retry_after(key, now=None):
    """Return remaining lockout seconds, or zero when the client is not blocked."""
    now = time.time() if now is None else now
    row = query("SELECT blocked_until FROM login_attempts WHERE key = ?", (key,), one=True)
    if row and row["blocked_until"] and row["blocked_until"] > now:
        return max(1, int(row["blocked_until"] - now + 0.999))
    return 0


def record_failed_login(key, now=None):
    """Record a failed attempt and start a cooldown after the configured limit."""
    now = time.time() if now is None else now
    db = get_db()
    with db:
        row = db.execute(
            "SELECT attempts, window_started FROM login_attempts WHERE key = ?", (key,)
        ).fetchone()
        if row is None or now - row["window_started"] >= WINDOW_SECONDS:
            db.execute(
                "INSERT INTO login_attempts (key, attempts, window_started, blocked_until) "
                "VALUES (?, 1, ?, NULL) "
                "ON CONFLICT(key) DO UPDATE SET attempts = 1, window_started = excluded.window_started, "
                "blocked_until = NULL",
                (key, now),
            )
            return
        attempts = row["attempts"] + 1
        blocked_until = now + LOCKOUT_SECONDS if attempts >= MAX_FAILED_ATTEMPTS else None
        db.execute(
            "UPDATE login_attempts SET attempts = ?, blocked_until = ? WHERE key = ?",
            (attempts, blocked_until, key),
        )


def clear_login_failures(key):
    """Clear the counter after a successful login."""
    db = get_db()
    with db:
        db.execute("DELETE FROM login_attempts WHERE key = ?", (key,))
