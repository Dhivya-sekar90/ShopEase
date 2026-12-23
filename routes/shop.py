"""Homepage, product listing, category browsing, search and product details."""
from flask import Blueprint, abort, current_app, g, redirect, render_template, request, session, url_for

from database.db import query
from utils.validators import parse_int

bp = Blueprint("shop", __name__)

PRODUCT_SELECT = (
    "SELECT p.*, c.name AS category_name FROM products p JOIN categories c ON c.id = p.category_id"
)


def recently_viewed_ids():
    values = session.get("recently_viewed_product_ids", [])
    return [value for value in values if isinstance(value, int) and value > 0][:6]


def recently_viewed_products(exclude_id=None):
    ids = [value for value in recently_viewed_ids() if value != exclude_id]
    if not ids:
        return []
    placeholders = ",".join("?" for _ in ids)
    rows = query(
        f"{PRODUCT_SELECT} WHERE p.is_active = 1 AND p.id IN ({placeholders})",
        ids,
    )
    by_id = {row["id"]: row for row in rows}
    return [by_id[product_id] for product_id in ids if product_id in by_id]


@bp.route("/")
def home():
    featured = query(f"{PRODUCT_SELECT} WHERE p.is_active = 1 AND p.stock > 0 ORDER BY p.id LIMIT 8")
    return render_template("shop/home.html", featured=featured)


@bp.route("/products")
def products():
    search = request.args.get("q", "").strip()[:80]
    category_id = parse_int(request.args.get("category", ""), 1, 10**9)
    page = parse_int(request.args.get("page", "1"), 1, 10**6) or 1
    per_page = current_app.config["PRODUCTS_PER_PAGE"]

    sort = request.args.get("sort", "newest")
    sort_options = {
        "newest": "p.id DESC",
        "price_low": "p.price ASC",
        "price_high": "p.price DESC",
        "name": "p.name COLLATE NOCASE ASC"
    }
    order_by = sort_options.get(sort, "p.id DESC")

    where, params = ["p.is_active = 1"], []
    if search:
        term = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        where.append("(p.name LIKE ? ESCAPE '\\' OR p.description LIKE ? ESCAPE '\\')")
        params += [f"%{term}%"] * 2
    if category_id:
        where.append("p.category_id = ?")
        params.append(category_id)
    condition = " AND ".join(where)

    total = query(f"SELECT COUNT(*) AS n FROM products p WHERE {condition}", params, one=True)["n"]
    pages = max(1, -(-total // per_page))
    page = min(page, pages)
    items = query(
        f"{PRODUCT_SELECT} WHERE {condition} ORDER BY {order_by} LIMIT ? OFFSET ?",
        params + [per_page, (page - 1) * per_page],
    )
    category = query("SELECT * FROM categories WHERE id = ?", (category_id,), one=True)
    return render_template("shop/products.html", products=items, search=search, category=category,
                           total=total, page=page, pages=pages, sort=sort)


@bp.route("/recently-viewed")
def recently_viewed():
    products = recently_viewed_products()
    valid_ids = [product["id"] for product in products]
    if "recently_viewed_product_ids" in session:
        session["recently_viewed_product_ids"] = valid_ids
    return render_template("shop/recently_viewed.html", products=products)


@bp.route("/recently-viewed/clear", methods=["POST"])
def clear_recently_viewed():
    session.pop("recently_viewed_product_ids", None)
    return redirect(url_for("shop.recently_viewed"))


@bp.route("/products/<int:product_id>")
def product_detail(product_id):
    product = query(f"{PRODUCT_SELECT} WHERE p.id = ? AND p.is_active = 1", (product_id,), one=True)
    if product is None:
        abort(404)

    viewed = [value for value in recently_viewed_ids() if value != product_id]
    session["recently_viewed_product_ids"] = [product_id] + viewed[:5]
    recent_products = recently_viewed_products(exclude_id=product_id)

    related = query(
        f"{PRODUCT_SELECT} WHERE p.is_active = 1 AND p.category_id = ? AND p.id != ? LIMIT 4",
        (product["category_id"], product_id),
    )
    rating_summary = query(
        "SELECT ROUND(AVG(rating), 1) AS average_rating, COUNT(*) AS review_count "
        "FROM product_reviews WHERE product_id = ? AND is_visible = 1",
        (product_id,), one=True,
    )
    reviews = query(
        """SELECT r.*, u.name AS reviewer_name FROM product_reviews r
           JOIN users u ON u.id = r.user_id
           WHERE r.product_id = ? AND r.is_visible = 1 ORDER BY r.created_at DESC, r.id DESC""",
        (product_id,),
    )
    questions = query(
        """SELECT q.*, u.name AS asker_name FROM product_questions q
           JOIN users u ON u.id = q.user_id
           WHERE q.product_id = ? ORDER BY q.created_at DESC, q.id DESC""",
        (product_id,),
    )
    user_review = None
    can_review = False
    if g.user and g.user["role"] == "customer":
        user_review = query(
            "SELECT * FROM product_reviews WHERE product_id = ? AND user_id = ?",
            (product_id, g.user["id"]), one=True,
        )
        can_review = query(
            """SELECT 1 FROM orders o JOIN order_items oi ON oi.order_id = o.id
               WHERE o.user_id = ? AND oi.product_id = ? AND o.status = 'Delivered' LIMIT 1""",
            (g.user["id"], product_id), one=True,
        ) is not None
    return render_template(
        "shop/product_detail.html", product=product, related=related,
        recent_products=recent_products, rating_summary=rating_summary, reviews=reviews,
        user_review=user_review, can_review=can_review, questions=questions,
    )
