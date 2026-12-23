"""Server-side validation for every user-submitted form."""
import re
from decimal import Decimal, InvalidOperation

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^[6-9][0-9]{9}$")
PINCODE_RE = re.compile(r"^[1-9][0-9]{5}$")


def clean(form, *fields):
    return {field: form.get(field, "").strip() for field in fields}


def _length(errors, value, label, low, high):
    if not low <= len(value) <= high:
        errors.append(f"{label} must be {low}-{high} characters.")


def validate_profile(data):
    errors = []
    _length(errors, data["name"], "Name", 2, 60)
    if not PHONE_RE.match(data["phone"]):
        errors.append("Enter a valid 10-digit mobile number.")
    return errors


def validate_password(password, confirm):
    errors = []
    if not 8 <= len(password) <= 128 or not re.search(r"[A-Za-z]", password) or not re.search(r"[0-9]", password):
        errors.append("Password must be 8-128 characters with at least one letter and one number.")
    if password != confirm:
        errors.append("Passwords do not match.")
    return errors


def validate_registration(data, password, confirm):
    errors = validate_profile(data)
    if len(data["email"]) > 120 or not EMAIL_RE.match(data["email"]):
        errors.append("Enter a valid email address.")
    return errors + validate_password(password, confirm)


def validate_address(data):
    """Return {field: message} so each problem can be shown beside its input."""
    errors = {}
    for field, label, low, high in (
        ("full_name", "Full name", 2, 60), ("line1", "Address line 1", 5, 120),
        ("line2", "Address line 2", 0, 120), ("city", "City", 2, 60), ("state", "State", 2, 60),
    ):
        value = data[field]
        if not value and low:
            errors[field] = f"{label} is required."
        elif not low <= len(value) <= high:
            errors[field] = f"{label} must be {low}-{high} characters."
        elif field in ("full_name", "city", "state") and not any(c.isalpha() for c in value):
            errors[field] = f"{label} must contain letters."
    if not PHONE_RE.match(data["phone"]):
        errors["phone"] = "Enter a valid 10-digit mobile number."
    if not PINCODE_RE.match(data["pincode"]):
        errors["pincode"] = "Enter a valid 6-digit PIN code."
    return errors


def parse_int(value, low, high):
    """Return the integer if it is within range, otherwise None."""
    value = str(value).strip()
    if not re.fullmatch(r"[0-9]{1,9}", value):
        return None
    number = int(value)
    return number if low <= number <= high else None


def parse_price(value):
    """Convert a rupee string such as '499.50' to paise, or None if invalid."""
    value = value.strip()
    # Plain digits only: Decimal would also accept "1e3", "1_000" and "+5".
    if not re.fullmatch(r"[0-9]{1,7}(\.[0-9]{1,2})?", value):
        return None
    try:
        amount = Decimal(value)
    except InvalidOperation:
        return None
    if not amount.is_finite() or not Decimal("1") <= amount <= Decimal("1000000"):
        return None
    if amount != amount.quantize(Decimal("0.01")):
        return None
    return int(amount * 100)
