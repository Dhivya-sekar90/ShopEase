"""Shopping cart: view, add, update quantity and remove."""
from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for

from database.db import execute, get_db, query
from utils.security import customer_required, safe_next
from utils.validators import parse_int

bp = Blueprint("cart", __name__, url_prefix="/cart")


def get_cart_items(user_id):
    return query(
        "SELECT ci.product_id, ci.quantity, p.name, p.price, "
        "COALESCE(p.discount_percent, 0) AS discount_percent, "
        "CASE WHEN COALESCE(p.discount_percent, 0) > 0 "
        "THEN (p.price * (100 - p.discount_percent) + 50) / 100 "
        "ELSE p.price END AS unit_price, "
        "p.stock, p.image, p.is_active, "
        "(CASE WHEN COALESCE(p.discount_percent, 0) > 0 "
        "THEN (p.price * (100 - p.discount_percent) + 50) / 100 "
        "ELSE p.price END) * ci.quantity AS subtotal FROM cart c "
        "JOIN cart_items ci ON ci.cart_id = c.id JOIN products p ON p.id = ci.product_id "
        "WHERE c.user_id = ? ORDER BY ci.id",
        (user_id,),
    )


def cart_total(items):
    """The only place a cart total is worked out: database prices, never form values."""
    return sum(i["subtotal"] for i in items if i["is_active"] and i["stock"] > 0)


def item_problem(item):
    """Explain why a cart line cannot be ordered, or return None."""
    if not item["is_active"]:
        return "No longer available. Please remove it."
    if item["stock"] == 0:
        return "Out of stock. Please remove it."
    if item["quantity"] > item["stock"]:
        return f"Only {item['stock']} left. Please reduce the quantity."
    return None


def max_quantity(product):
    return min(product["stock"], current_app.config["MAX_CART_QUANTITY"])


def add_to_cart(user_id, product_id, quantity):
    """Add units to a cart without ever exceeding the current stock.

    Stock is read inside the write transaction, so a change made by another
    request cannot slip in between the check and the insert.
    Returns (added, product).
    """
    db = get_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        product = db.execute("SELECT * FROM products WHERE id = ? AND is_active = 1",
                             (product_id,)).fetchone()
        if product is None:
            return False, None
        db.execute("INSERT OR IGNORE INTO cart (user_id) VALUES (?)", (user_id,))
        cart_id = db.execute("SELECT id FROM cart WHERE user_id = ?", (user_id,)).fetchone()["id"]
        row = db.execute("SELECT quantity FROM cart_items WHERE cart_id = ? AND product_id = ?",
                         (cart_id, product_id)).fetchone()
        wanted = quantity + (row["quantity"] if row else 0)
        if wanted > max_quantity(product):
            return False, product
        db.execute(
            "INSERT INTO cart_items (cart_id, product_id, quantity) VALUES (?, ?, ?) "
            "ON CONFLICT (cart_id, product_id) DO UPDATE SET quantity = excluded.quantity",
            (cart_id, product_id, wanted),
        )
    return True, product


def limit_message(product):
    allowed = max_quantity(product)
    if not allowed:
        return f"{product['name']} is out of stock."
    return f"You can have at most {allowed} of {product['name']} in your cart."


@bp.route("/")
@customer_required
def view_cart():
    items = get_cart_items(g.user["id"])
    problems = {i["product_id"]: item_problem(i) for i in items if item_problem(i)}
    unavailable = [i for i in items if not i["is_active"] or i["stock"] == 0]
    total = cart_total(items)
    return render_template("shop/cart.html", items=items, problems=problems, total=total,
                           unavailable_count=len(unavailable), max_quantity=max_quantity)


@bp.post("/add/<int:product_id>")
@customer_required
def add(product_id):
    back = safe_next(request.form.get("next"), url_for("cart.view_cart"))
    product = query("SELECT * FROM products WHERE id = ? AND is_active = 1", (product_id,), one=True)
    if product is None:
        abort(404)
    quantity = parse_int(request.form.get("quantity", "1"), 1, current_app.config["MAX_CART_QUANTITY"])
    if quantity is None:
        flash("Enter a valid quantity.", "danger")
        return redirect(back)

    added, product = add_to_cart(g.user["id"], product_id, quantity)
    if product is None:
        abort(404)
    if added:
        flash(f"{product['name']} added to your cart.", "success")
    else:
        flash(limit_message(product), "warning")
    return redirect(back)


@bp.post("/update/<int:product_id>")
@customer_required
def update(product_id):
    product = query("SELECT * FROM products WHERE id = ?", (product_id,), one=True)
    if product is None:
        abort(404)
    allowed = max_quantity(product)
    quantity = parse_int(request.form.get("quantity", ""), 1, allowed)
    if not product["is_active"] or allowed == 0:
        flash(f"{product['name']} is not available. Please remove it from your cart.", "warning")
    elif quantity is None:
        flash(f"Quantity must be a whole number from 1 to {allowed}.", "danger")
    elif execute(
        "UPDATE cart_items SET quantity = ? WHERE product_id = ? "
        "AND cart_id = (SELECT id FROM cart WHERE user_id = ?)",
        (quantity, product_id, g.user["id"]),
    ).rowcount:
        flash("Cart updated.", "success")
    else:
        flash("That item is no longer in your cart.", "warning")
    return redirect(url_for("cart.view_cart"))


@bp.post("/clear")
@customer_required
def clear():
    execute("DELETE FROM cart_items WHERE cart_id = (SELECT id FROM cart WHERE user_id = ?)",
            (g.user["id"],))
    flash("Your cart has been cleared.", "info")
    return redirect(url_for("cart.view_cart"))


@bp.post("/remove-unavailable")
@customer_required
def remove_unavailable():
    removed = execute(
        "DELETE FROM cart_items WHERE cart_id = (SELECT id FROM cart WHERE user_id = ?) "
        "AND product_id IN (SELECT id FROM products WHERE is_active = 0 OR stock = 0)",
        (g.user["id"],),
    ).rowcount
    flash(f"Removed {removed} unavailable item(s) from your cart.", "info")
    return redirect(url_for("cart.view_cart"))


@bp.post("/remove/<int:product_id>")
@customer_required
def remove(product_id):
    execute(
        "DELETE FROM cart_items WHERE product_id = ? AND cart_id = (SELECT id FROM cart WHERE user_id = ?)",
        (product_id, g.user["id"]),
    )
    flash("Item removed from your cart.", "info")
    return redirect(url_for("cart.view_cart"))
