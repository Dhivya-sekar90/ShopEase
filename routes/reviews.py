"""Verified-purchase product reviews and ratings."""
from flask import Blueprint, flash, g, redirect, request, url_for

from database.db import execute, query
from utils.security import customer_required
from utils.validators import parse_int

bp = Blueprint("reviews", __name__)


@bp.post("/products/<int:product_id>/reviews")
@customer_required
def submit_review(product_id):
    product = query(
        "SELECT id FROM products WHERE id = ? AND is_active = 1",
        (product_id,), one=True,
    )
    if product is None:
        return ("Product not found.", 404)

    purchase = query(
        """SELECT o.id FROM orders o
           JOIN order_items oi ON oi.order_id = o.id
           WHERE o.user_id = ? AND oi.product_id = ? AND o.status = 'Delivered'
           ORDER BY o.updated_at DESC, o.id DESC LIMIT 1""",
        (g.user["id"], product_id), one=True,
    )
    if purchase is None:
        flash("A delivered purchase is required before reviewing this product.", "warning")
        return redirect(url_for("shop.product_detail", product_id=product_id) + "#reviews")

    rating = parse_int(request.form.get("rating", ""), 1, 5)
    review_text = request.form.get("review_text", "").strip()
    errors = []
    if rating is None:
        errors.append("Choose a rating from 1 to 5 stars.")
    if not 10 <= len(review_text) <= 1000:
        errors.append("Review must be 10-1000 characters.")
    if errors:
        for error in errors:
            flash(error, "danger")
        return redirect(url_for("shop.product_detail", product_id=product_id) + "#reviews")

    execute(
        """INSERT INTO product_reviews (user_id, product_id, order_id, rating, review_text)
           VALUES (?, ?, ?, ?, ?)
           ON CONFLICT(user_id, product_id) DO UPDATE SET
             order_id = excluded.order_id,
             rating = excluded.rating,
             review_text = excluded.review_text,
             updated_at = datetime('now', 'localtime')""",
        (g.user["id"], product_id, purchase["id"], rating, review_text),
    )
    flash("Your verified-purchase review has been saved.", "success")
    return redirect(url_for("shop.product_detail", product_id=product_id) + "#reviews")
