"""Customer notification inbox and read-state actions."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from database.db import execute, query
from utils.security import customer_required

bp = Blueprint("notifications", __name__)


@bp.route("/notifications")
@customer_required
def inbox():
    view = request.args.get("view", "all").strip().lower()
    if view not in ("all", "unread", "read"):
        view = "all"
    conditions = ["user_id = ?"]
    params = [g.user["id"]]
    if view == "unread":
        conditions.append("is_read = 0")
    elif view == "read":
        conditions.append("is_read = 1")
    notifications = query(
        "SELECT * FROM notifications WHERE " + " AND ".join(conditions) + " ORDER BY id DESC",
        params,
    )
    unread_count = query(
        "SELECT COUNT(*) AS total FROM notifications WHERE user_id = ? AND is_read = 0",
        (g.user["id"],), one=True,
    )["total"]
    return render_template(
        "account/notifications.html",
        notifications=notifications,
        unread_count=unread_count,
        view=view,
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


@bp.post("/notifications/clear-read")
@customer_required
def clear_read():
    """Delete only read notifications belonging to the signed-in customer."""
    removed = execute(
        "DELETE FROM notifications WHERE user_id = ? AND is_read = 1",
        (g.user["id"],),
    ).rowcount
    flash(f"Removed {removed} read notification(s).", "success")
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
