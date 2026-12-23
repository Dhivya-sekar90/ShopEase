"""Customer product comparison using a small session-based shortlist."""
from flask import Blueprint, flash, redirect, render_template, session, url_for

from database.db import query

bp = Blueprint("compare", __name__)


def selected_ids():
    values = session.get("compare_product_ids", [])
    clean = []
    for value in values:
        if isinstance(value, int) and value > 0 and value not in clean:
            clean.append(value)
    return clean[:4]


@bp.get("/compare")
def view():
    ids = selected_ids()
    products = []
    if ids:
        placeholders = ",".join("?" for _ in ids)
        rows = query(
            f"""SELECT p.*, c.name AS category_name
                FROM products p JOIN categories c ON c.id = p.category_id
                WHERE p.is_active = 1 AND p.id IN ({placeholders})""",
            ids,
        )
        by_id = {row["id"]: row for row in rows}
        products = [by_id[product_id] for product_id in ids if product_id in by_id]
        session["compare_product_ids"] = [product["id"] for product in products]
    return render_template("shop/compare.html", products=products, compare_limit=4)


@bp.post("/compare/add/<int:product_id>")
def add(product_id):
    product = query("SELECT id FROM products WHERE id = ? AND is_active = 1", (product_id,), one=True)
    if product is None:
        flash("That product is not available for comparison.", "warning")
        return redirect(url_for("shop.products"))

    ids = selected_ids()
    if product_id in ids:
        flash("This product is already in your comparison list.", "info")
    elif len(ids) >= 4:
        flash("You can compare up to 4 products at a time.", "warning")
    else:
        ids.append(product_id)
        session["compare_product_ids"] = ids
        flash("Product added to comparison.", "success")
    return redirect(url_for("compare.view"))


@bp.post("/compare/remove/<int:product_id>")
def remove(product_id):
    session["compare_product_ids"] = [
        value for value in selected_ids() if value != product_id
    ]
    flash("Product removed from comparison.", "info")
    return redirect(url_for("compare.view"))


@bp.post("/compare/clear")
def clear():
    session.pop("compare_product_ids", None)
    flash("Comparison list cleared.", "info")
    return redirect(url_for("compare.view"))
