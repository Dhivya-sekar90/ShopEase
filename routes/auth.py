"""Customer registration, login, logout and profile."""
import re\nimport sqlite3

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from database.db import execute, query
from utils.security import customer_required, login_user, safe_next
from utils.login_limiter import clear_login_failures, login_limit_key, record_failed_login, retry_after
from utils.validators import clean, validate_password, validate_profile, validate_registration

bp = Blueprint("auth", __name__)


def flash_all(errors):
    for error in errors:
        flash(error, "danger")


@bp.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("shop.home"))
    data = {}
    if request.method == "POST":
        data = clean(request.form, "name", "email", "phone")
        data["email"] = data["email"].lower()
        password = request.form.get("password", "")
        errors = validate_registration(data, password, request.form.get("confirm_password", ""))
        if not errors:
            try:
                execute(
                    "INSERT INTO users (name, email, phone, password_hash) VALUES (?, ?, ?, ?)",
                    (data["name"], data["email"], data["phone"], generate_password_hash(password)),
                )
                flash("Account created. Please log in.", "success")
                return redirect(url_for("auth.login"))
            except sqlite3.IntegrityError:
                errors = ["An account with this email already exists."]
        flash_all(errors)
    return render_template("auth/register.html", data=data)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("shop.home"))
    email = ""
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        key = login_limit_key("customer", request.remote_addr)
        remaining = retry_after(key)
        if remaining:
            flash(f"Too many failed login attempts. Try again in {remaining} seconds.", "danger")
            return render_template("auth/login.html", email=email), 429, {"Retry-After": str(remaining)}
        user = query("SELECT * FROM users WHERE email = ? AND role = 'customer'", (email,), one=True)
        if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
            clear_login_failures(key)
            login_user(user)
            flash(f"Welcome back, {user['name']}!", "success")
            return redirect(safe_next(request.args.get("next"), url_for("shop.home")))
        record_failed_login(key)
        remaining = retry_after(key)
        if remaining:
            flash(f"Too many failed login attempts. Try again in {remaining} seconds.", "danger")
            return render_template("auth/login.html", email=email), 429, {"Retry-After": str(remaining)}
        flash("Invalid email or password.", "danger")
    return render_template("auth/login.html", email=email)


@bp.post("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("shop.home"))


@bp.route("/profile", methods=["GET", "POST"])
@customer_required
def profile():
    if request.method == "POST":
        if request.form.get("action") == "password":
            password = request.form.get("password", "")
            errors = validate_password(password, request.form.get("confirm_password", ""))
            if not check_password_hash(g.user["password_hash"], request.form.get("current_password", "")):
                errors.insert(0, "Current password is incorrect.")
            if not errors:
                execute("UPDATE users SET password_hash = ? WHERE id = ?",
                        (generate_password_hash(password), g.user["id"]))
                flash("Password changed.", "success")
                return redirect(url_for("auth.profile"))
        else:
            data = clean(request.form, "name", "email", "phone")
            data["email"] = data["email"].lower()
            errors = validate_profile({"name": data["name"], "phone": data["phone"]})
            if len(data["email"]) > 120 or not re.fullmatch(r"[^@\\s]+@[^@\\s]+\\.[^@\\s]+", data["email"]):
                errors.append("Enter a valid email address.")
            if not errors:
                duplicate = query("SELECT 1 FROM users WHERE email = ? COLLATE NOCASE AND id != ?",
                                  (data["email"], g.user["id"]), one=True)
                if duplicate:
                    errors.append("An account with this email already exists.")
                else:
                    execute("UPDATE users SET name = ?, email = ?, phone = ? WHERE id = ?",
                            (data["name"], data["email"], data["phone"], g.user["id"]))
                    flash("Profile updated.", "success")
                    return redirect(url_for("auth.profile"))
        flash_all(errors)
    return render_template("account/profile.html")
