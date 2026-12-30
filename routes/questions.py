"""Customer questions about products."""
from flask import Blueprint, abort, flash, g, redirect, request, url_for

from database.db import execute, query
from utils.security import customer_required

bp = Blueprint("questions", __name__)


@bp.post("/products/<int:product_id>/questions")
@customer_required
def ask_question(product_id):
    product = query(
        "SELECT id FROM products WHERE id = ? AND is_active = 1",
        (product_id,), one=True,
    )
    if product is None:
        abort(404)

    question = request.form.get("question", "").strip()
    if not 10 <= len(question) <= 500:
        flash("Question must be 10-500 characters.", "danger")
    else:
        execute(
            "INSERT INTO product_questions (product_id, user_id, question) VALUES (?, ?, ?)",
            (product_id, g.user["id"], question),
        )
        flash("Question submitted.", "success")
    return redirect(url_for("shop.product_detail", product_id=product_id) + "#questions")
