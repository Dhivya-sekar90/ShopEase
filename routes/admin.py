"""Administrator login, dashboard, products, stock, customers, orders and sales."""
import csv
import io
import os
import re
import sqlite3
from datetime import date

from flask import Blueprint, Response, abort, current_app, flash, g, redirect, render_template, request, url_for
from werkzeug.security import check_password_hash

from database.db import execute, get_db, query
from utils.helpers import ORDER_FLOW, next_statuses
from utils.security import admin_required, login_user
from utils.login_limiter import clear_login_failures, login_limit_key, record_failed_login, retry_after
from utils.validators import clean, parse_int, parse_price

bp = Blueprint("admin", __name__, url_prefix="/admin")

LOW_STOCK = 5


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user and g.user["role"] == "admin":
        return redirect(url_for("admin.dashboard"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        key = login_limit_key("admin", request.remote_addr)
        remaining = retry_after(key)
        if remaining:
            flash(f"Too many failed login attempts. Try again in {remaining} seconds.", "danger")
            return render_template("admin/login.html"), 429, {"Retry-After": str(remaining)}
        user = query("SELECT * FROM users WHERE email = ? AND role = 'admin'", (email,), one=True)
        if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
            clear_login_failures(key)
            login_user(user)
            return redirect(url_for("admin.dashboard"))
        record_failed_login(key)
        remaining = retry_after(key)
        if remaining:
            flash(f"Too many failed login attempts. Try again in {remaining} seconds.", "danger")
            return render_template("admin/login.html"), 429, {"Retry-After": str(remaining)}
        flash("Invalid administrator credentials.", "danger")
    return render_template("admin/login.html")


@bp.route("/")
@admin_required
def dashboard():
    stats = query(
        "SELECT (SELECT COUNT(*) FROM products) AS products, "
        "(SELECT COUNT(*) FROM users WHERE role = 'customer') AS customers, "
        "(SELECT COUNT(*) FROM orders) AS orders, "
        "(SELECT COALESCE(SUM(total), 0) FROM orders WHERE status = 'Delivered') AS revenue",
        one=True,
    )
    recent = query(
        "SELECT o.*, u.name AS customer FROM orders o JOIN users u ON u.id = o.user_id "
        "ORDER BY o.id DESC LIMIT 5"
    )
    low_stock = query(
        "SELECT * FROM products WHERE is_active = 1 AND stock <= ? ORDER BY stock", (LOW_STOCK,)
    )
    return render_template("admin/dashboard.html", stats=stats, recent=recent, low_stock=low_stock)


@bp.route("/customers")
@admin_required
def customers():
    search = request.args.get("q", "").strip()[:80]
    page = parse_int(request.args.get("page", "1"), 1, 10**6) or 1
    per_page = 20
    where = "u.role = 'customer'"
    params = []
    if search:
        term = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        where += " AND (u.name LIKE ? ESCAPE '\\\\' OR u.email LIKE ? ESCAPE '\\\\' OR u.phone LIKE ? ESCAPE '\\\\')"
        params.extend([f"%{term}%"] * 3)
    total = query(
        "SELECT COUNT(*) AS total FROM users u WHERE " + where,
        params, one=True,
    )["total"]
    pages = max(1, -(-total // per_page))
    page = min(page, pages)
    sort = request.args.get("sort", "newest").strip().lower()
    ordering = {
        "newest": "u.id DESC",
        "name": "u.name COLLATE NOCASE ASC, u.id DESC",
        "orders": "order_count DESC, u.id DESC",
    }
    if sort not in ordering:
        sort = "newest"
    rows = query(
        "SELECT u.id, u.name, u.email, u.phone, u.created_at, COUNT(o.id) AS order_count "
        "FROM users u LEFT JOIN orders o ON o.user_id = u.id WHERE " + where +
        " GROUP BY u.id ORDER BY " + ordering[sort] + " LIMIT ? OFFSET ?",
        params + [per_page, (page - 1) * per_page],
    )
    return render_template("admin/customers.html", customers=rows, search=search,
                           page=page, pages=pages, total=total, sort=sort)

@bp.route("/customers/export")
@admin_required
def export_customers():
    """Download customer contact and order summary data for administrators."""
    rows = query(
        """SELECT u.id, u.name, u.email, u.phone, u.created_at,
                  COUNT(o.id) AS order_count
           FROM users u
           LEFT JOIN orders o ON o.user_id = u.id
           WHERE u.role = 'customer'
           GROUP BY u.id
           ORDER BY u.id DESC"""
    )
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(("Customer ID", "Name", "Email", "Phone", "Joined",
                     "Order Count"))

    def safe_cell(value):
        value = "" if value is None else str(value)
        if value.startswith(("=", "+", "-", "@", "\t", "\r")):
            return "'" + value
        return value

    for row in rows:
        writer.writerow(safe_cell(row[key]) for key in
                        ("id", "name", "email", "phone", "created_at", "order_count"))

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=shopease-customers.csv"},
    )


# ---------------------------------------------------------------- Products

def _filtered_admin_products():
    """Return the inventory rows selected by the product page's view and search."""
    rows = query(
        "SELECT p.*, c.name AS category_name FROM products p "
        "JOIN categories c ON c.id = p.category_id ORDER BY p.id DESC"
    )
    filters = {
        "all": lambda p: True,
        "active": lambda p: p["is_active"],
        "inactive": lambda p: not p["is_active"],
        "low": lambda p: p["is_active"] and 0 < p["stock"] <= LOW_STOCK,
        "out": lambda p: p["is_active"] and p["stock"] == 0,
    }
    counts = {key: sum(1 for p in rows if keep(p)) for key, keep in filters.items()}
    view = request.args.get("view", "all")
    if view not in filters:
        view = "all"
    search = request.args.get("q", "").strip()[:80]

    matching = [p for p in rows if filters[view](p) and search.casefold() in p["name"].casefold()]
    per_page = 20
    total = len(matching)
    total_pages = max(1, (total + per_page - 1) // per_page)
    page = min(parse_int(request.args.get("page", "1"), 1, 10**9) or 1, total_pages)
    shown = matching[(page - 1) * per_page:page * per_page]
=======
    shown = [p for p in rows if filters[view](p) and search.casefold() in p["name"].casefold()]
    return shown, counts, view, search


@bp.route("/products")
@admin_required
def products():
    shown, counts, view, search = _filtered_admin_products()

    return render_template("admin/products.html", products=shown, low_stock=LOW_STOCK,
                           counts=counts, view=view, search=search, page=page,
                           total_pages=total_pages, total_products=total)


def image_choices():
    folder = os.path.join(current_app.static_folder, "images")
    allowed = (".svg", ".png", ".jpg", ".jpeg", ".webp")
    return sorted(name for name in os.listdir(folder) if name.lower().endswith(allowed))


def product_form(product_id=None):
    """Shared add/edit handler."""
    data = {"image": "placeholder.svg", "is_active": 1, "discount_percent": 0}
    if product_id:
        row = query("SELECT * FROM products WHERE id = ?", (product_id,), one=True)
        if row is None:
            abort(404)
        data = dict(row, price=f"{row['price'] / 100:.2f}")
    categories = query("SELECT * FROM categories ORDER BY name")
    images = image_choices()
    errors = {}

    if request.method == "POST":
        data = clean(request.form, "name", "description", "price", "stock", "category_id", "image", "discount_percent")
        data["is_active"] = 1 if request.form.get("is_active") else 0
        price = parse_price(data["price"])
        stock = parse_int(data["stock"], 0, 100000)
        discount_percent = parse_int(data["discount_percent"] or "0", 0, 100)
        category_id = parse_int(data["category_id"], 1, 10**9)

        if not 2 <= len(data["name"]) <= 100:
            errors["name"] = "Name must be 2-100 characters."
        elif not any(c.isalpha() for c in data["name"]):
            errors["name"] = "Name must contain letters."
        elif query("SELECT 1 FROM products WHERE name = ? COLLATE NOCASE AND id != ?",
                   (data["name"], product_id or 0), one=True):
            errors["name"] = "Another product already has this name."
        if not 10 <= len(data["description"]) <= 1000:
            errors["description"] = "Description must be 10-1000 characters."
        if price is None:
            errors["price"] = "Price must be between 1 and 10,00,000 with at most 2 decimals."
        if stock is None:
            errors["stock"] = "Stock must be a whole number from 0 to 100000."
        if discount_percent is None:
            errors["discount_percent"] = "Discount must be a whole number from 0 to 100."
        if category_id not in {c["id"] for c in categories}:
            errors["category_id"] = "Select a valid category."
        if data["image"] not in images:
            errors["image"] = "Select a valid image."

        if not errors:
            values = (category_id, data["name"], data["description"], price, stock,
                      data["image"], data["is_active"], discount_percent)
            if product_id:
                execute(
                    "UPDATE products SET category_id=?, name=?, description=?, price=?, stock=?, "
                    "image=?, is_active=?, discount_percent=? WHERE id=?", values + (product_id,))
                flash("Product updated.", "success")
            else:
                execute(
                    "INSERT INTO products (category_id, name, description, price, stock, image, is_active, discount_percent) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", values)
                flash("Product added.", "success")
            return redirect(url_for("admin.products"))
        for message in errors.values():
            flash(message, "danger")

    return render_template("admin/product_form.html", data=data, categories=categories,
                           images=images, product_id=product_id, errors=errors)


@bp.route("/products/add", methods=["GET", "POST"])
@admin_required
def add_product():
    return product_form()


@bp.route("/products/<int:product_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_product(product_id):
    return product_form(product_id)


@bp.post("/products/<int:product_id>/stock")
@admin_required
def update_stock(product_id):
    stock = parse_int(request.form.get("stock", ""), 0, 100000)
    if stock is None:
        flash("Stock must be a whole number from 0 to 100000.", "danger")
    elif execute("UPDATE products SET stock = ? WHERE id = ?", (stock, product_id)).rowcount:
        name = query("SELECT name FROM products WHERE id = ?", (product_id,), one=True)["name"]
        flash(f"Stock updated: {name} now has {stock}.", "success")
    else:
        abort(404)
    return redirect(url_for("admin.products"))


@bp.post("/products/bulk-stock")
@admin_required
def bulk_stock_update():
    """Validate every requested stock change before applying the batch."""
    raw = request.form.get("stock_updates", "")
    updates = []
    errors = []
    for line_number, line in enumerate(raw.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        parts = line.split(":")
        if len(parts) != 2:
            errors.append(f"Line {line_number}: use product_id:stock.")
            continue
        product_id = parse_int(parts[0], 1, 2**31 - 1)
        stock = parse_int(parts[1], 0, 100000)
        if product_id is None or stock is None:
            errors.append(f"Line {line_number}: enter a valid product ID and stock (0-100000).")
        elif any(existing[0] == product_id for existing in updates):
            errors.append(f"Line {line_number}: product ID {product_id} is duplicated.")
        else:
            updates.append((product_id, stock))
    if not updates:
        errors.append("Enter at least one stock update.")
    if len(updates) > 100:
        errors.append("A batch can contain at most 100 products.")
    if not errors:
        db = get_db()
        with db:
            db.execute("BEGIN IMMEDIATE")
            found = {row["id"] for row in db.execute(
                "SELECT id FROM products WHERE id IN (" + ",".join("?" for _ in updates) + ")",
                [item[0] for item in updates]).fetchall()}
            missing = [str(product_id) for product_id, _ in updates if product_id not in found]
            if missing:
                errors.append("Unknown product ID(s): " + ", ".join(missing))
            else:
                db.executemany("UPDATE products SET stock = ? WHERE id = ?",
                               [(stock, product_id) for product_id, stock in updates])
    if errors:
        for message in errors:
            flash(message, "danger")
    else:
        flash(f"Stock updated for {len(updates)} product(s).", "success")
    return redirect(url_for("admin.products"))


@bp.post("/products/<int:product_id>/toggle")
@admin_required
def toggle_product(product_id):
    if not execute("UPDATE products SET is_active = 1 - is_active WHERE id = ?", (product_id,)).rowcount:
        abort(404)
    product = query("SELECT name, is_active FROM products WHERE id = ?", (product_id,), one=True)
    state = "active and visible to customers" if product["is_active"] else "inactive and hidden"
    flash(f"{product['name']} is now {state}.", "success")
    return redirect(url_for("admin.products"))


@bp.post("/products/<int:product_id>/delete")
@admin_required
def delete_product(product_id):
    product = query("SELECT name FROM products WHERE id = ?", (product_id,), one=True)
    if product is None:
        abort(404)
    if query("SELECT 1 FROM order_items WHERE product_id = ?", (product_id,), one=True):
        execute("UPDATE products SET is_active = 0 WHERE id = ?", (product_id,))
        flash(f"{product['name']} appears in orders, so it was deactivated instead of deleted.", "warning")
    else:
        execute("DELETE FROM products WHERE id = ?", (product_id,))
        flash(f"{product['name']} was deleted.", "success")
    return redirect(url_for("admin.products"))


@bp.route("/products/export")
@admin_required
def export_inventory():
    """Download the currently selected product inventory for administrators."""
    rows, _counts, _view, _search = _filtered_admin_products()
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(("Product ID", "Product", "Category", "Price (INR)",
                     "Stock", "Discount (%)", "Status"))

    def safe_cell(value):
        value = "" if value is None else str(value)
        if value.startswith(("=", "+", "-", "@", "\t", "\r")):
            return "'" + value
        return value

    for row in rows:
        writer.writerow((
            safe_cell(row["id"]),
            safe_cell(row["name"]),
            safe_cell(row["category_name"]),
            safe_cell(f'{row["price"] / 100:.2f}'),
            safe_cell(row["stock"]),
            safe_cell(row["discount_percent"]),
            safe_cell("Active" if row["is_active"] else "Inactive"),
        ))

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=shopease-inventory.csv"},
    )


# ---------------------------------------------------------------- Coupons

@bp.route("/coupons")
@admin_required
def coupons():
    rows = query("SELECT * FROM coupons ORDER BY id DESC")
    return render_template("admin/coupons.html", coupons=rows)


def coupon_form(coupon_id=None):
    data = {"code": "", "discount_type": "percentage", "discount_value": "",
            "expires_at": "", "usage_limit": ""}
    if coupon_id:
        row = query("SELECT * FROM coupons WHERE id = ?", (coupon_id,), one=True)
        if row is None:
            abort(404)
        value = row["discount_value"]
        display_value = (str(value) if row["discount_type"] == "percentage"
                         else f"{value // 100}.{value % 100:02d}")
        data = {"code": row["code"], "discount_type": row["discount_type"],
                "discount_value": display_value, "expires_at": row["expires_at"] or "",
                "usage_limit": str(row["usage_limit"] or "")}

    if request.method == "POST":
        data = clean(request.form, "code", "discount_type", "discount_value",
                     "expires_at", "usage_limit")
        data["code"] = data["code"].upper()
        errors = []
        if not re.fullmatch(r"[A-Z0-9_-]{3,30}", data["code"]):
            errors.append("Coupon code must be 3-30 characters using letters, numbers, hyphens or underscores.")
        if data["discount_type"] == "percentage":
            value = parse_int(data["discount_value"], 1, 100)
            if value is None:
                errors.append("Percentage discount must be a whole number from 1 to 100.")
        elif data["discount_type"] == "fixed":
            value = parse_price(data["discount_value"])
            if value is None:
                errors.append("Fixed discount must be between 1 and 10,00,000 with at most 2 decimals.")
        else:
            value = None
            errors.append("Select a valid discount type.")

        expires_at = data["expires_at"] or None
        if expires_at:
            try:
                date.fromisoformat(expires_at)
            except ValueError:
                errors.append("Enter a valid coupon expiry date.")
        usage_limit = None
        if data["usage_limit"]:
            usage_limit = parse_int(data["usage_limit"], 1, 1000000)
            if usage_limit is None:
                errors.append("Usage limit must be a whole number from 1 to 1000000.")

        if not errors:
            try:
                if coupon_id:
                    execute("UPDATE coupons SET code = ?, discount_type = ?, discount_value = ?, "
                            "expires_at = ?, usage_limit = ? WHERE id = ?",
                            (data["code"], data["discount_type"], value, expires_at, usage_limit, coupon_id))
                    flash("Coupon updated.", "success")
                else:
                    execute("INSERT INTO coupons (code, discount_type, discount_value, expires_at, usage_limit) "
                            "VALUES (?, ?, ?, ?, ?)",
                            (data["code"], data["discount_type"], value, expires_at, usage_limit))
                    flash("Coupon created.", "success")
                return redirect(url_for("admin.coupons"))
            except sqlite3.IntegrityError:
                errors.append("A coupon with this code already exists.")
        for message in errors:
            flash(message, "danger")

    return render_template("admin/coupon_form.html", data=data, coupon_id=coupon_id)


@bp.route("/coupons/add", methods=["GET", "POST"])
@admin_required
def add_coupon():
    return coupon_form()


@bp.route("/coupons/<int:coupon_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_coupon(coupon_id):
    return coupon_form(coupon_id)


@bp.post("/coupons/<int:coupon_id>/toggle")
@admin_required
def toggle_coupon(coupon_id):
    if not execute("UPDATE coupons SET is_active = 1 - is_active WHERE id = ?", (coupon_id,)).rowcount:
        abort(404)
    coupon = query("SELECT code, is_active FROM coupons WHERE id = ?", (coupon_id,), one=True)
    flash(f"Coupon {coupon['code']} is now {'active' if coupon['is_active'] else 'inactive'}.", "success")
    return redirect(url_for("admin.coupons"))


# ---------------------------------------------------------------- Orders and sales

def _filtered_admin_orders():
    status = request.args.get("status", "")
    search = request.args.get("q", "").strip()[:80]
    start_date = request.args.get("from_date", "").strip()
    end_date = request.args.get("to_date", "").strip()
    try:
        if start_date and date.fromisoformat(start_date).isoformat() != start_date:
            raise ValueError
        if end_date and date.fromisoformat(end_date).isoformat() != end_date:
            raise ValueError
        if start_date and end_date and start_date > end_date:
            raise ValueError
    except ValueError:
        flash("Enter valid order date filters and ensure the start date is not after the end date.", "warning")
        start_date = end_date = ""

    sql = "SELECT o.*, u.name AS customer, u.email AS customer_email FROM orders o JOIN users u ON u.id = o.user_id"
    clauses = []
    params = []
    if status in ORDER_FLOW + ["Cancelled"]:
        clauses.append("o.status = ?")
        params.append(status)
    else:
        status = ""
    if search:
        term = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        clauses.append("(u.name LIKE ? ESCAPE '\\\\' OR u.email LIKE ? ESCAPE '\\\\')")
        params.extend([f"%{term}%"] * 2)
        if search.isdecimal():
            clauses.append("o.id = ?")
            params.append(int(search))
    if start_date:
        clauses.append("date(o.created_at) >= date(?)")
        params.append(start_date)
    if end_date:
        clauses.append("date(o.created_at) <= date(?)")
        params.append(end_date)
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    return sql + " ORDER BY o.id DESC", params, status, search, start_date, end_date


@bp.route("/orders")
@admin_required
def orders():
    sql, params, status, search, start_date, end_date = _filtered_admin_orders()
    page = parse_int(request.args.get("page", "1"), 1, 10**9) or 1
    per_page = 20
    total = query(
        f"SELECT COUNT(*) AS total FROM ({sql}) AS filtered_orders", params, one=True
    )["total"]
    total_pages = max(1, (total + per_page - 1) // per_page)
    page = min(page, total_pages)
    rows = query(sql + " LIMIT ? OFFSET ?", params + [per_page, (page - 1) * per_page])
    return render_template(
        "admin/orders.html", orders=rows, status=status, search=search,
        start_date=start_date, end_date=end_date, page=page,
        total_pages=total_pages, total_orders=total,
    )


@bp.route("/orders/export")
@admin_required
def export_orders():
    sql, params, _status, _search, _start_date, _end_date = _filtered_admin_orders()
    rows = query(sql, params)
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(("Order ID", "Date", "Customer", "Email", "Status",
                     "Total (paise)", "Discount (paise)", "Coupon"))

    def safe_cell(value):
        value = "" if value is None else str(value)
        if value.startswith(("=", "+", "-", "@", "\\t", "\\r")):
            return "'" + value
        return value

    for row in rows:
        writer.writerow(safe_cell(row[key]) for key in
                        ("id", "created_at", "customer", "customer_email", "status",
                         "total", "discount", "coupon_code"))

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=shopease-orders.csv"},
    )


@bp.route("/orders/<int:order_id>")
@admin_required
def order_detail(order_id):
    order = query(
        "SELECT o.*, u.name AS customer, u.email, a.full_name, a.phone, a.line1, a.line2, a.city, "
        "a.state, a.pincode, p.method AS payment_method, p.status AS payment_status FROM orders o "
        "JOIN users u ON u.id = o.user_id JOIN addresses a ON a.id = o.address_id "
        "JOIN payments p ON p.order_id = o.id WHERE o.id = ?",
        (order_id,), one=True,
    )
    if order is None:
        abort(404)
    items = query("SELECT * FROM order_items WHERE order_id = ?", (order_id,))
    return render_template("admin/order_detail.html", order=order, items=items,
                           choices=next_statuses(order["status"]))


@bp.post("/orders/<int:order_id>/status")
@admin_required
def update_status(order_id):
    new_status = request.form.get("status", "")
    db = get_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        order = db.execute("SELECT status, user_id FROM orders WHERE id = ?", (order_id,)).fetchone()
        if order is None:
            abort(404)
        seen = request.form.get("current_status")
        if seen and seen != order["status"]:
            flash(f"This order is already {order['status']}. Check it and try again.", "warning")
        elif new_status not in next_statuses(order["status"]):
            allowed = " or ".join(next_statuses(order["status"])) or "no further change"
            flash(f"That status change is not allowed. A {order['status']} order allows {allowed}.",
                  "danger")
        else:
            db.execute(
                "UPDATE orders SET status = ?, updated_at = datetime('now', 'localtime') WHERE id = ?",
                (new_status, order_id))
            db.execute(
                "INSERT INTO notifications (user_id, title, message, link) VALUES (?, ?, ?, ?)",
                (order["user_id"], "Order status updated",
                 f"Your order #{order_id} is now {new_status}.", f"/orders/{order_id}"),
            )
            if new_status == "Delivered":
                db.execute("UPDATE payments SET status = 'Paid' WHERE order_id = ?", (order_id,))
            elif new_status == "Cancelled":
                db.execute("UPDATE payments SET status = 'Cancelled' WHERE order_id = ?", (order_id,))
                for item in db.execute(
                        "SELECT product_id, quantity FROM order_items WHERE order_id = ?",
                        (order_id,)).fetchall():
                    db.execute("UPDATE products SET stock = stock + ? WHERE id = ?",
                               (item["quantity"], item["product_id"]))
            flash(f"Order #{order_id} is now {new_status}.", "success")
    return redirect(url_for("admin.order_detail", order_id=order_id))



def _sales_date_range():
=======
def _sales_date_filters():

    start_date = request.args.get("from_date", "").strip()
    end_date = request.args.get("to_date", "").strip()
    try:
        if start_date and date.fromisoformat(start_date).isoformat() != start_date:
            raise ValueError
        if end_date and date.fromisoformat(end_date).isoformat() != end_date:
            raise ValueError
        if start_date and end_date and start_date > end_date:
            raise ValueError
    except ValueError:
        flash("Enter valid sales dates and ensure the start date is not after the end date.", "warning")
        return "", ""
    return start_date, end_date



def _sales_where(alias="o"):
    start_date, end_date = _sales_date_range()
    clauses = [f"date({alias}.created_at) >= date(?)"] if start_date else []
    params = [start_date] if start_date else []
=======
def _sales_date_clause(alias="o"):
    start_date, end_date = _sales_date_filters()
    clauses = []
    params = []
    if start_date:
        clauses.append(f"date({alias}.created_at) >= date(?)")
        params.append(start_date)

    if end_date:
        clauses.append(f"date({alias}.created_at) <= date(?)")
        params.append(end_date)
    return (" AND ".join(clauses), params, start_date, end_date)


@bp.route("/sales")
@admin_required
def sales():

    where, params, start_date, end_date = _sales_where()
    scope = (" AND " + where) if where else ""
    summary = query(
        "SELECT COALESCE(SUM(CASE WHEN status = 'Delivered' THEN total END), 0) AS delivered, "
        "COALESCE(SUM(CASE WHEN status NOT IN ('Delivered', 'Cancelled') THEN total END), 0) AS open_value, "
        "COALESCE(SUM(status != 'Cancelled'), 0) AS valid_orders, "
        "COALESCE(AVG(CASE WHEN status != 'Cancelled' THEN total END), 0) AS average "
        "FROM orders o WHERE 1=1" + scope, params, one=True,
    )
    daily = query(
        "SELECT date(created_at) AS day, COUNT(*) AS orders, SUM(o.total) AS value FROM orders o "
        "WHERE o.status != 'Cancelled'" + scope + " GROUP BY day ORDER BY day DESC LIMIT 14", params,
=======
    where, params, start_date, end_date = _sales_date_clause("o")
    scope = (" AND " + where) if where else ""
    summary = query(
        "SELECT COALESCE(SUM(CASE WHEN o.status = 'Delivered' THEN o.total END), 0) AS delivered, "
        "COALESCE(SUM(CASE WHEN o.status NOT IN ('Delivered', 'Cancelled') THEN o.total END), 0) AS open_value, "
        "COALESCE(SUM(o.status != 'Cancelled'), 0) AS valid_orders, "
        "COALESCE(AVG(CASE WHEN o.status != 'Cancelled' THEN o.total END), 0) AS average "
        "FROM orders o WHERE 1=1" + scope, params, one=True,
    )
    daily = query(
        "SELECT date(o.created_at) AS day, COUNT(*) AS orders, SUM(o.total) AS value "
        "FROM orders o WHERE o.status != 'Cancelled'" + scope +
        " GROUP BY day ORDER BY day DESC LIMIT 14", params,

    )
    top = query(
        "SELECT i.product_name, SUM(i.quantity) AS units, SUM(i.quantity * i.unit_price) AS value "
        "FROM order_items i JOIN orders o ON o.id = i.order_id WHERE o.status != 'Cancelled'"
        + (" AND " + where if where else "") +
        " GROUP BY i.product_id, i.product_name ORDER BY units DESC LIMIT 10", params,

    )
    by_status = query(
        "SELECT o.status, COUNT(*) AS n FROM orders o WHERE 1=1" + scope + " GROUP BY status", params,
    )
=======
    )
    by_status = query(
        "SELECT o.status, COUNT(*) AS n FROM orders o WHERE 1=1" + scope + " GROUP BY o.status", params,
    )

    return render_template("admin/sales.html", summary=summary, daily=daily, top=top,
                           by_status=by_status, start_date=start_date, end_date=end_date)





@bp.route("/sales/export")
@admin_required
def export_sales():

    where, params, _start_date, _end_date = _sales_where("o")
    date_clause = (" AND " + where) if where else ""
    rows = query(
        "SELECT o.id, o.created_at, u.name AS customer_name, u.email, "
        "o.status, o.total, o.discount, o.coupon_code "
        "FROM orders o JOIN users u ON u.id = o.user_id "
        "WHERE o.status != 'Cancelled'" + date_clause + " ORDER BY o.id",
        params,
=======
    where, params, _start_date, _end_date = _sales_date_clause("o")
    date_filter = (" AND " + where) if where else ""
    rows = query(
        """SELECT o.id, o.created_at, u.name AS customer_name, u.email,
                  o.status, o.total, o.discount, o.coupon_code
           FROM orders o JOIN users u ON u.id = o.user_id
           WHERE o.status != 'Cancelled'
           """ + date_filter + " ORDER BY o.id", params

    )
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(("Order ID", "Date", "Customer", "Email", "Status",
                     "Total (paise)", "Discount (paise)", "Coupon"))

    def safe_cell(value):
        value = "" if value is None else str(value)
        if value.startswith(("=", "+", "-", "@", "\t", "\r")):
            return "'" + value
        return value

    for row in rows:
        writer.writerow([safe_cell(row[key]) for key in
                         ("id", "created_at", "customer_name", "email", "status",
                          "total", "discount", "coupon_code")])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=shopease-sales.csv"},
    )


# ---------------------------------------------------------------- Product questions

@bp.route("/questions")
@admin_required
def questions():
    rows = query(
        """SELECT q.*, p.name AS product_name, u.name AS customer_name
           FROM product_questions q
           JOIN products p ON p.id = q.product_id
           JOIN users u ON u.id = q.user_id
           ORDER BY CASE WHEN q.answer = '' THEN 0 ELSE 1 END, q.created_at DESC"""
    )
    return render_template("admin/questions.html", questions=rows)


@bp.post("/questions/<int:question_id>/answer")
@admin_required
def answer_question(question_id):
    answer = request.form.get("answer", "").strip()
    if not 2 <= len(answer) <= 1000:
        flash("Answer must be 2-1000 characters.", "danger")
    else:
        question = query(
            "SELECT user_id, product_id FROM product_questions WHERE id = ?",
            (question_id,), one=True,
        )
        if question is None:
            abort(404)
        execute(
            """UPDATE product_questions SET answer = ?,
               answered_at = datetime('now', 'localtime') WHERE id = ?""",
            (answer, question_id),
        )
        execute(
            "INSERT INTO notifications (user_id, title, message, link) VALUES (?, ?, ?, ?)",
            (question["user_id"], "Your product question was answered",
             "An administrator answered your question.",
             f"/products/{question['product_id']}#questions"),
        )
        flash("Answer saved.", "success")
    return redirect(url_for("admin.questions"))


# ---------------------------------------------------------------- Product review moderation

@bp.route("/reviews")
@admin_required
def reviews():
    rows = query(
        """SELECT r.*, p.name AS product_name, u.name AS customer_name
           FROM product_reviews r
           JOIN products p ON p.id = r.product_id
           JOIN users u ON u.id = r.user_id
           ORDER BY r.is_visible ASC, r.created_at DESC, r.id DESC"""
    )
    return render_template("admin/reviews.html", reviews=rows)


@bp.post("/reviews/<int:review_id>/visibility")
@admin_required
def toggle_review_visibility(review_id):
    review = query("SELECT is_visible FROM product_reviews WHERE id = ?", (review_id,), one=True)
    if review is None:
        abort(404)
    new_visibility = 0 if review["is_visible"] else 1
    execute("UPDATE product_reviews SET is_visible = ? WHERE id = ?", (new_visibility, review_id))
    flash("Review is now visible." if new_visibility else "Review has been hidden.", "success")
    return redirect(url_for("admin.reviews"))
