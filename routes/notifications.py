"""Customer notification inbox and read-state actions."""
from flask import Blueprint, abort, flash, g, redirect, render_template, url_for

from database.db import execute, query
from utils.security import customer_required

bp = Blueprint("notifications", __name__)


@bp.route("/notifications")
@customer_required
def inbox():
    notifications = query(
        "SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC",
        (g.user["id"],),
    )
    unread_count = query(
        "SELECT COUNT(*) AS total FROM notifications WHERE user_id = ? AND is_read = 0",
        (g.user["id"],), one=True,
    )["total"]
    return render_template(
        "account/notifications.html",
        notifications=notifications,
        unread_count=unread_count,
    )


@bp.post("/notifications/<int:notification_id>/read")
@customer_required
def mark_read(notification_id):
    changed = execute(
        "UPDATE notifications SET is_read = 1 WHERE id = ? AND user_id = ?",
        (notification_id, g.user["id"]),
    ).rowcount
    if not changed:
        abort(404)
    return redirect(url_for("notifications.inbox"))


@bp.post("/notifications/read-all")
@customer_required
def mark_all_read():
    execute(
        "UPDATE notifications SET is_read = 1 WHERE user_id = ? AND is_read = 0",
        (g.user["id"],),
    )
    flash("All notifications marked as read.", "success")
    return redirect(url_for("notifications.inbox"))
