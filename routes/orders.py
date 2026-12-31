"""Checkout, order placement, confirmation, history and tracking."""
import secrets

from flask import Blueprint, Response, abort, flash, g, redirect, render_template, request, session, url_for

from database.db import get_db, query
from routes.cart import cart_total, get_cart_items, item_problem
from utils.security import customer_required
from utils.validators import clean, validate_address

bp = Blueprint("orders", __name__)

ADDRESS_FIELDS = ("full_name", "phone", "line1", "line2", "city", "state", "pincode")


class CheckoutError(Exception):
    pass


def coupon_discount(code, subtotal):
    """Return an active coupon and its capped discount in integer paise."""
    code = (code or "").strip().upper()
    if not code:
        return None, 0
    coupon = query(
        "SELECT * FROM coupons WHERE code = ? COLLATE NOCASE AND is_active = 1 "
        "AND (expires_at IS NULL OR date(expires_at) >= date('now', 'localtime')) "
        "AND (usage_limit IS NULL OR usage_count < usage_limit)",
        (code,), one=True,
    )
    if coupon is None:
        raise CheckoutError("This coupon is invalid or inactive, expired or has reached its usage limit.")
    if coupon["discount_type"] == "percentage":
        discount = (subtotal * coupon["discount_value"] + 50) // 100
    else:
        discount = coupon["discount_value"]
    return coupon, min(subtotal, discount)


def order_for_token(user_id, token):
    """Return the id of the order already created from this checkout page, if any."""
    if not token:
        return None
    row = query("SELECT id FROM orders WHERE user_id = ? AND checkout_token = ?",
                (user_id, token), one=True)
    return row["id"] if row else None


def place_order(user_id, address, expected_total, coupon_code=None, token=None):
    """Create address, order, items and payment, and reduce stock, in one transaction."""
    db = get_db()
    with db:
        db.execute("BEGIN IMMEDIATE")  # lock so two customers cannot buy the same last item
        existing = order_for_token(user_id, token)
        if existing:
            return existing
        items = get_cart_items(user_id)
        if not items:
            raise CheckoutError("Your cart is empty.")
        for item in items:
            problem = item_problem(item)
            if problem:
                raise CheckoutError(f"{item['name']}: {problem}")
        subtotal = cart_total(items)
        coupon, discount = coupon_discount(coupon_code, subtotal) if coupon_code else (None, 0)
        total = subtotal - discount
        if str(total) != str(expected_total):
            raise CheckoutError("Prices or quantities changed. Please review your order and confirm again.")

        columns = ", ".join(ADDRESS_FIELDS)
        address_id = db.execute(
            f"INSERT INTO addresses (user_id, {columns}) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [user_id] + [address[f] for f in ADDRESS_FIELDS],
        ).lastrowid
        order_id = db.execute(
            "INSERT INTO orders (user_id, address_id, total, coupon_code, discount, checkout_token) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, address_id, total, coupon["code"] if coupon else None, discount, token),
        ).lastrowid
        if coupon:
            updated = db.execute(
                "UPDATE coupons SET usage_count = usage_count + 1 WHERE id = ? AND is_active = 1 "
                "AND (expires_at IS NULL OR date(expires_at) >= date('now', 'localtime')) "
                "AND (usage_limit IS NULL OR usage_count < usage_limit)",
                (coupon["id"],),
            )
            if updated.rowcount != 1:
                raise CheckoutError("This coupon is no longer available.")
        for item in items:
            db.execute(
                "INSERT INTO order_items (order_id, product_id, product_name, unit_price, quantity) "
                "VALUES (?, ?, ?, ?, ?)",
                (order_id, item["product_id"], item["name"], item["unit_price"], item["quantity"]),
            )
            db.execute("UPDATE products SET stock = stock - ? WHERE id = ?",
                       (item["quantity"], item["product_id"]))
        db.execute("INSERT INTO payments (order_id, amount) VALUES (?, ?)", (order_id, total))
        db.execute("DELETE FROM cart_items WHERE cart_id = (SELECT id FROM cart WHERE user_id = ?)",
                   (user_id,))
    return order_id


@bp.route("/checkout", methods=["GET", "POST"])
@customer_required
def checkout():
    # A repeated submit arrives after the cart is already empty, so check this first.
    token = request.form.get("checkout_token", "")[:64] or None
    if request.method == "POST":
        existing = order_for_token(g.user["id"], token)
        if existing:
            flash("This order was already placed.", "info")
            return redirect(url_for("orders.confirmation", order_id=existing))

    items = get_cart_items(g.user["id"])
    if not items:
        flash("Your cart is empty.", "warning")
        return redirect(url_for("shop.products"))
    if any(item_problem(i) for i in items):
        flash("Please fix the highlighted items before checkout.", "warning")
        return redirect(url_for("cart.view_cart"))

    subtotal = cart_total(items)
    coupon_code = session.get("coupon_code")
    try:
        coupon, discount = coupon_discount(coupon_code, subtotal) if coupon_code else (None, 0)
    except CheckoutError:
        session.pop("coupon_code", None)
        coupon, discount, coupon_code = None, 0, None

    errors = {}
    if request.method == "POST":
        data = clean(request.form, *ADDRESS_FIELDS)
        errors = validate_address(data)
        if request.form.get("payment_method") != "cod":
            errors["payment_method"] = "Only Cash on Delivery is available."
        if not errors:
            try:
                order_id = place_order(
                    g.user["id"], data, request.form.get("expected_total"), session.get("coupon_code"),
                    token
                )
                session.pop("coupon_code", None)
                return redirect(url_for("orders.confirmation", order_id=order_id))
            except CheckoutError as error:
                flash(str(error), "warning")
                return redirect(url_for("cart.view_cart"))
        for message in errors.values():
            flash(message, "danger")
    else:
        last = query("SELECT * FROM addresses WHERE user_id = ? ORDER BY id DESC LIMIT 1",
                     (g.user["id"],), one=True)
        data = dict(last) if last else {"full_name": g.user["name"], "phone": g.user["phone"]}

    return render_template("shop/checkout.html", items=items, data=data, total=subtotal,
                           coupon=coupon, discount=discount, payable_total=subtotal - discount,
                           errors=errors, checkout_token=token or secrets.token_urlsafe(16))


@bp.post("/checkout/coupon/apply")
@customer_required
def apply_coupon():
    items = get_cart_items(g.user["id"])
    if not items:
        flash("Your cart is empty.", "warning")
        return redirect(url_for("cart.view_cart"))
    code = request.form.get("coupon_code", "").strip().upper()
    try:
        coupon, _ = coupon_discount(code, cart_total(items))
        session["coupon_code"] = coupon["code"]
        flash(f"Coupon {coupon['code']} applied.", "success")
    except CheckoutError as error:
        flash(str(error), "danger")
    return redirect(url_for("orders.checkout"))


@bp.post("/checkout/coupon/remove")
@customer_required
def remove_coupon():
    session.pop("coupon_code", None)
    flash("Coupon removed.", "info")
    return redirect(url_for("orders.checkout"))


def get_own_order(order_id):
    """404 for missing orders and for orders that belong to someone else."""
    order = query(
        "SELECT o.*, a.full_name, a.phone, a.line1, a.line2, a.city, a.state, a.pincode, "
        "p.method AS payment_method, p.status AS payment_status FROM orders o "
        "JOIN addresses a ON a.id = o.address_id AND a.user_id = o.user_id "
        "JOIN payments p ON p.order_id = o.id WHERE o.id = ? AND o.user_id = ?",
        (order_id, g.user["id"]),
        one=True,
    )
    if order is None:
        abort(404)
    items = query("SELECT * FROM order_items WHERE order_id = ?", (order_id,))
    return order, items


@bp.post("/orders/<int:order_id>/cancel")
@customer_required
def cancel_order(order_id):
    """Let customers cancel their own orders before dispatch, restoring reserved stock once."""
    db = get_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        order = db.execute(
            "SELECT status FROM orders WHERE id = ? AND user_id = ?",
            (order_id, g.user["id"]),
        ).fetchone()
        if order is None:
            abort(404)
        if order["status"] not in ("Pending", "Confirmed"):
            flash("This order can no longer be cancelled online.", "warning")
        else:
            db.execute(
                "UPDATE orders SET status = 'Cancelled', updated_at = datetime('now', 'localtime') "
                "WHERE id = ? AND user_id = ? AND status IN ('Pending', 'Confirmed')",
                (order_id, g.user["id"]),
            )
            items = db.execute(
                "SELECT product_id, quantity FROM order_items WHERE order_id = ?", (order_id,)
            ).fetchall()
            for item in items:
                db.execute(
                    "UPDATE products SET stock = stock + ? WHERE id = ?",
                    (item["quantity"], item["product_id"]),
                )
            db.execute("UPDATE payments SET status = 'Cancelled' WHERE order_id = ?", (order_id,))
            db.execute(
                "INSERT INTO notifications (user_id, title, message, link) VALUES (?, ?, ?, ?)",
                (g.user["id"], "Order cancelled",
                 f"Your order #{order_id} has been cancelled.", f"/orders/{order_id}"),
            )
            flash(f"Order #{order_id} cancelled successfully.", "success")
    return redirect(url_for("orders.detail", order_id=order_id))


@bp.route("/orders")
@customer_required
def history():
    status = request.args.get("status", "").strip()
    search = request.args.get("q", "").strip()[:20]
    allowed_statuses = ("Pending", "Confirmed", "Shipped", "Out for Delivery", "Delivered", "Cancelled")
    clauses = ["o.user_id = ?"]
    params = [g.user["id"]]
    if status in allowed_statuses:
        clauses.append("o.status = ?")
        params.append(status)
    else:
        status = ""
    if search:
        if search.isdecimal() and int(search) <= 2**63 - 1:
            clauses.append("o.id = ?")
            params.append(int(search))
        else:
            # Ignore malformed or out-of-range IDs instead of overflowing SQLite integers.
            search = ""
    orders = query(
        "SELECT o.*, SUM(i.quantity) AS item_count FROM orders o "
        "JOIN order_items i ON i.order_id = o.id WHERE " + " AND ".join(clauses) +
        " GROUP BY o.id ORDER BY o.id DESC",
        params,
    )
    return render_template("account/orders.html", orders=orders, status=status, search=search)


@bp.route("/orders/export")
@customer_required
def export_history():
    """Export only the signed-in customer's order history and active filters."""
    import csv
    import io
    status = request.args.get("status", "").strip()
    allowed = ("Pending", "Confirmed", "Shipped", "Out for Delivery", "Delivered", "Cancelled")
    search = request.args.get("q", "").strip()[:20]
    clauses = ["o.user_id = ?"]
    params = [g.user["id"]]
    if status in allowed:
        clauses.append("o.status = ?")
        params.append(status)
    if search.isdecimal() and int(search) <= 2**63 - 1:
        clauses.append("o.id = ?")
        params.append(int(search))
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(("Order ID", "Placed", "Status", "Total (INR)", "Items"))
    rows = query(
        "SELECT o.id, o.created_at, o.status, o.total, "
        "COALESCE(SUM(i.quantity), 0) AS item_count FROM orders o "
        "LEFT JOIN order_items i ON i.order_id = o.id WHERE " + " AND ".join(clauses) +
        " GROUP BY o.id ORDER BY o.id DESC", params)
    for row in rows:
        writer.writerow((row["id"], row["created_at"], row["status"],
                         f'{row["total"] / 100:.2f}', row["item_count"]))
    return Response(output.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=my-shopease-orders.csv"})


@bp.route("/orders/<int:order_id>")
@customer_required
def detail(order_id):
    order, items = get_own_order(order_id)
    return render_template("account/order_detail.html", order=order, items=items)


@bp.post("/orders/<int:order_id>/reorder")
@customer_required
def reorder(order_id):
    """Add available items from an owned past order to the current cart."""
    order, items = get_own_order(order_id)
    from routes.cart import add_to_cart
    added = 0
    unavailable = []
    for item in items:
        product = query("SELECT id, name, stock, is_active FROM products WHERE id = ?",
                        (item["product_id"],), one=True)
        if product is None or not product["is_active"] or product["stock"] < 1:
            unavailable.append(item["product_name"])
            continue
        quantity = min(item["quantity"], product["stock"], 10)
        success, current = add_to_cart(g.user["id"], item["product_id"], quantity)
        if success:
            added += 1
        else:
            unavailable.append(item["product_name"])
    if added:
        flash(f"Added {added} available item(s) from order #{order_id} to your cart.", "success")
    if unavailable:
        flash("Unavailable or stock-limited items: " + ", ".join(unavailable), "warning")
    if not added:
        flash("No items from this order could be added.", "info")
    return redirect(url_for("cart.view_cart"))


@bp.route("/orders/<int:order_id>/invoice")
@customer_required
def invoice(order_id):
    """Download an invoice built only from the signed-in customer's saved order."""
    order, items = get_own_order(order_id)
    html = render_template("account/invoice.html", order=order, items=items)
    response = Response(html, content_type="text/html; charset=utf-8")
    response.headers["Content-Disposition"] = f'attachment; filename="shopease-invoice-{order_id}.html"'
    return response


@bp.route("/orders/<int:order_id>/confirmation")
@customer_required
def confirmation(order_id):
    order, items = get_own_order(order_id)
    return render_template("account/confirmation.html", order=order, items=items)
