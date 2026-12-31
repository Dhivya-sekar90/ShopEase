"""Customer wishlist."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from database.db import execute, query
from routes.cart import add_to_cart, limit_message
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

    added, product = add_to_cart(g.user["id"], product_id, 1)
    if not added:
        flash(limit_message(product) if product else "This product is no longer available.", "warning")
        return redirect(back)
    execute("DELETE FROM wishlist WHERE user_id = ? AND product_id = ?", (g.user["id"], product_id))
    flash(f"{item['name']} moved to your cart.", "success")
    return redirect(back)


@bp.post("/clear")
@customer_required
def clear():
    """Remove only the signed-in customer's saved wishlist items."""
    removed = execute("DELETE FROM wishlist WHERE user_id = ?", (g.user["id"],)).rowcount
    if removed:
        flash(f"Removed {removed} item(s) from your wishlist.", "info")
    else:
        flash("Your wishlist is already empty.", "info")
    return redirect(url_for("wishlist.view_wishlist"))
