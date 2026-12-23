"""Customer wishlist."""
from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for

from database.db import execute, get_db, query
from utils.security import customer_required, safe_next

bp = Blueprint("wishlist", __name__, url_prefix="/wishlist")


@bp.route("/")
@customer_required
def view_wishlist():
    items = query(
        "SELECT p.*, c.name AS category_name FROM wishlist w "
        "JOIN products p ON p.id = w.product_id JOIN categories c ON c.id = p.category_id "
        "WHERE w.user_id = ? ORDER BY w.id DESC",
        (g.user["id"],),
    )
    return render_template("shop/wishlist.html", products=items)


@bp.post("/add/<int:product_id>")
@customer_required
def add(product_id):
    if not query("SELECT 1 FROM products WHERE id = ? AND is_active = 1", (product_id,), one=True):
        abort(404)
    execute("INSERT OR IGNORE INTO wishlist (user_id, product_id) VALUES (?, ?)",
            (g.user["id"], product_id))
    flash("Added to your wishlist.", "success")
    return redirect(safe_next(request.form.get("next"), url_for("wishlist.view_wishlist")))


@bp.post("/remove/<int:product_id>")
@customer_required
def remove(product_id):
    execute("DELETE FROM wishlist WHERE user_id = ? AND product_id = ?", (g.user["id"], product_id))
    flash("Removed from your wishlist.", "info")
    return redirect(safe_next(request.form.get("next"), url_for("wishlist.view_wishlist")))


@bp.post("/move-to-cart/<int:product_id>")
@customer_required
def move_to_cart(product_id):
    back = safe_next(request.form.get("next"), url_for("wishlist.view_wishlist"))
    item = query(
        "SELECT p.id, p.name, p.stock, p.is_active FROM wishlist w "
        "JOIN products p ON p.id = w.product_id "
        "WHERE w.user_id = ? AND p.id = ?",
        (g.user["id"], product_id),
        one=True,
    )
    if item is None:
        abort(404)
    if not item["is_active"]:
        flash("This product is no longer available.", "warning")
        return redirect(back)
    if item["stock"] < 1:
        flash("This product is out of stock and remains in your wishlist.", "warning")
        return redirect(back)

    db = get_db()
    with db:
        db.execute("INSERT OR IGNORE INTO cart (user_id) VALUES (?)", (g.user["id"],))
        cart_id = db.execute(
            "SELECT id FROM cart WHERE user_id = ?", (g.user["id"],)
        ).fetchone()["id"]
        current = db.execute(
            "SELECT quantity FROM cart_items WHERE cart_id = ? AND product_id = ?",
            (cart_id, product_id),
        ).fetchone()
        quantity = (current["quantity"] if current else 0) + 1
        maximum = min(item["stock"], current_app.config["MAX_CART_QUANTITY"])
        if quantity > maximum:
            flash(
                f"You can have at most {maximum} of {item['name']} in your cart.",
                "warning",
            )
            return redirect(back)
        db.execute(
            "INSERT INTO cart_items (cart_id, product_id, quantity) VALUES (?, ?, ?) "
            "ON CONFLICT (cart_id, product_id) DO UPDATE SET quantity = excluded.quantity",
            (cart_id, product_id, quantity),
        )
        db.execute(
            "DELETE FROM wishlist WHERE user_id = ? AND product_id = ?",
            (g.user["id"], product_id),
        )

    flash(f"{item['name']} moved to your cart.", "success")
    return redirect(back)
