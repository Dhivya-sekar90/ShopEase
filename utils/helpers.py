"""Template filters, shared template data and order-status rules."""
from flask import g

from database.db import query

ORDER_FLOW = ["Pending", "Confirmed", "Shipped", "Out for Delivery", "Delivered"]

STATUS_COLOURS = {
    "Pending": "warning",
    "Confirmed": "info",
    "Shipped": "primary",
    "Out for Delivery": "primary",
    "Delivered": "success",
    "Cancelled": "danger",
}


def next_statuses(current):
    """Orders move forward one step at a time, or are cancelled before delivery."""
    if current in ("Delivered", "Cancelled"):
        return []
    return [ORDER_FLOW[ORDER_FLOW.index(current) + 1], "Cancelled"]


def money(paise):
    """Format paise using Indian digit grouping, e.g. 12345600 -> ₹1,23,456.00."""
    rupees, cents = divmod(int(paise or 0), 100)
    digits = str(rupees)
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return f"₹{','.join(groups + [tail])}.{cents:02d}"


def register_template_helpers(app):
    app.add_template_filter(money)
    app.jinja_env.globals.update(STATUS_COLOURS=STATUS_COLOURS, ORDER_FLOW=ORDER_FLOW)

    @app.context_processor
    def shared_data():
        data = {"nav_categories": [], "cart_count": 0, "wishlist_ids": set()}
        data["nav_categories"] = query("SELECT * FROM categories ORDER BY name")
        user = g.get("user")
        if user and user["role"] == "customer":
            data["cart_count"] = query(
                "SELECT COALESCE(SUM(ci.quantity), 0) AS n FROM cart c "
                "JOIN cart_items ci ON ci.cart_id = c.id WHERE c.user_id = ?",
                (user["id"],),
                one=True,
            )["n"]
            data["wishlist_ids"] = {
                row["product_id"]
                for row in query("SELECT product_id FROM wishlist WHERE user_id = ?", (user["id"],))
            }
        return data
