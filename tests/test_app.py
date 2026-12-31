"""End-to-end workflow tests using Flask's test client and a temporary database."""
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app import create_app  # noqa: E402
from database.db import query  # noqa: E402

ADDRESS = {"full_name": "Asha Kumar", "phone": "9876543210", "line1": "12 Lake View Road",
           "line2": "", "city": "Chennai", "state": "Tamil Nadu", "pincode": "600001",
           "payment_method": "cod"}


class ShopEaseTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.app = create_app({"TESTING": True, "DATABASE": os.path.join(self.folder.name, "t.db"),
                               "ADMIN_EMAIL": "admin@shopease.com", "ADMIN_PASSWORD": "Admin@123"})
        self.client = self.app.test_client()

    def tearDown(self):
        self.folder.cleanup()

    # ---- helpers
    def token(self, client):
        client.get("/login")
        with client.session_transaction() as session:
            if "_csrf" not in session:
                session["_csrf"] = "test-token"
            return session["_csrf"]

    def post(self, url, data=None, client=None, follow=True):
        client = client or self.client
        return client.post(url, data={**(data or {}), "csrf_token": self.token(client)},
                           follow_redirects=follow)

    def row(self, sql, params=()):
        with self.app.app_context():
            return query(sql, params, one=True)

    def register(self, email="asha@example.com", client=None):
        return self.post("/register", {"name": "Asha", "email": email, "phone": "9876543210",
                                       "password": "Secret123", "confirm_password": "Secret123"}, client)

    def login(self, email="asha@example.com", client=None):
        return self.post("/login", {"email": email, "password": "Secret123"}, client)

    def admin(self):
        client = self.app.test_client()
        page = self.post("/admin/login", {"email": "admin@shopease.com", "password": "Admin@123"}, client)
        self.assertIn(b"Dashboard", page.data)
        return client

    def order(self, quantity=2, product=1):
        self.register()
        self.login()
        self.post(f"/cart/add/{product}", {"quantity": str(quantity)})
        price = self.row("SELECT price FROM products WHERE id=?", (product,))["price"]
        return self.post("/checkout", {**ADDRESS, "expected_total": str(price * quantity)})

    # ---- customer workflows
    def test_registration_login_profile_logout(self):
        self.assertIn(b"Account created", self.register().data)
        self.assertIn(b"already exists", self.register("ASHA@example.com").data)
        stored = self.row("SELECT password_hash FROM users WHERE email='asha@example.com'")[0]
        self.assertNotIn("Secret123", stored)
        self.assertIn(b"Invalid email or password",
                      self.post("/login", {"email": "asha@example.com", "password": "wrong"}).data)
        self.assertIn(b"Welcome back", self.login().data)
        self.assertIn(b"Profile updated",
                      self.post("/profile", {"name": "Asha K", "phone": "9123456780"}).data)
        self.assertIn(b"Password changed", self.post("/profile", {
            "action": "password", "current_password": "Secret123",
            "password": "Newpass123", "confirm_password": "Newpass123"}).data)
        self.assertIn(b"logged out", self.post("/logout").data)
        self.assertEqual(self.client.get("/profile").status_code, 302)

    def test_invalid_registration(self):
        page = self.post("/register", {"name": "A", "email": "bad", "phone": "123",
                                       "password": "short", "confirm_password": "other"})
        for text in (b"Name must be", b"valid email", b"10-digit", b"Password must", b"do not match"):
            self.assertIn(text, page.data)

    def test_browsing_category_search_detail(self):
        self.assertIn(b"Featured products", self.client.get("/").data)
        self.assertIn(b"12 products", self.client.get("/products").data)
        self.assertIn(b"3 products", self.client.get("/products?category=1").data)
        self.assertIn(b"Yoga Mat", self.client.get("/products?q=yoga").data)
        self.assertIn(b"0 products", self.client.get("/products?q=%25_").data)
        self.assertEqual(self.client.get("/products?category=abc&page=zz").status_code, 200)
        self.assertIn(b"Add to cart", self.client.get("/products/1").data)
        self.assertEqual(self.client.get("/products/999").status_code, 404)

    def test_cart_and_wishlist(self):
        self.register()
        self.login()
        self.assertIn(b"added to your cart", self.post("/cart/add/1", {"quantity": "1"}).data)
        self.post("/cart/add/1", {"quantity": "2"})
        self.assertEqual(self.row("SELECT quantity FROM cart_items")[0], 3)
        self.assertIn(b"Cart updated", self.post("/cart/update/1", {"quantity": "5"}).data)
        for bad in ("0", "-1", "11", "abc"):
            self.post("/cart/update/1", {"quantity": bad})
        self.assertEqual(self.row("SELECT quantity FROM cart_items")[0], 5)
        self.assertIn(b"out of stock", self.post("/cart/add/12", {"quantity": "1"}).data)
        self.post("/cart/remove/1")
        self.assertIsNone(self.row("SELECT 1 FROM cart_items"))
        self.post("/wishlist/add/2")
        self.post("/wishlist/add/2")
        self.assertEqual(self.row("SELECT COUNT(*) FROM wishlist")[0], 1)
        self.assertIn(b"Smart Watch", self.client.get("/wishlist/").data)
        self.post("/wishlist/remove/2")
        self.assertIn(b"wishlist is empty", self.client.get("/wishlist/").data)

    def test_wishlist_item_can_move_to_cart_and_respects_stock(self):
        self.register()
        self.login()
        self.post("/wishlist/add/2")
        moved = self.post("/wishlist/move-to-cart/2")
        self.assertIn(b"moved to your cart", moved.data)
        self.assertEqual(self.row("SELECT quantity FROM cart_items WHERE product_id=2")[0], 1)
        self.assertIsNone(self.row("SELECT 1 FROM wishlist WHERE product_id=2"))
        self.post("/wishlist/add/2")
        self.post("/cart/update/2", {"quantity": "10"})
        blocked = self.post("/wishlist/move-to-cart/2")
        self.assertIn(b"at most", blocked.data)
        self.assertEqual(self.row("SELECT quantity FROM cart_items WHERE product_id=2")[0], 10)
        self.assertIsNotNone(self.row("SELECT 1 FROM wishlist WHERE product_id=2"))

    def test_checkout_history_tracking(self):
        page = self.order()
        self.assertIn(b"Your order is placed", page.data)
        self.assertEqual(self.row("SELECT stock FROM products WHERE id=1")[0], 23)
        self.assertEqual(self.row("SELECT total FROM orders")[0], 499800)
        self.assertEqual(self.row("SELECT method FROM payments")[0], "Cash on Delivery")
        self.assertIsNone(self.row("SELECT 1 FROM cart_items"))
        self.assertIn(b"Track order", self.client.get("/orders").data)
        self.assertIn(b"Out for Delivery", self.client.get("/orders/1").data)


    def test_customer_can_download_only_their_own_order_invoice(self):
        self.order(quantity=1)
        response = self.client.get("/orders/1/invoice")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.content_type)
        self.assertIn('attachment; filename="shopease-invoice-1.html"',
                      response.headers["Content-Disposition"])
        self.assertIn(b"ShopEase - Order Invoice", response.data)
        self.assertIn(b"Asha Kumar", response.data)
        self.assertIn(b"Wireless Headphones", response.data)

        other = self.app.test_client()
        self.register("other@example.com", other)
        self.login("other@example.com", other)
        self.assertEqual(other.get("/orders/1/invoice").status_code, 404)

    def test_checkout_validation_and_stale_total(self):
        self.register()
        self.login()
        self.post("/cart/add/1", {"quantity": "1"})
        bad = self.post("/checkout", {**ADDRESS, "pincode": "12", "expected_total": "249900"})
        self.assertIn(b"6-digit PIN", bad.data)
        stale = self.post("/checkout", {**ADDRESS, "expected_total": "1"})
        self.assertIn(b"changed", stale.data)
        self.assertIsNone(self.row("SELECT 1 FROM orders"))

    # ---- admin workflows
    def test_admin_products(self):
        admin = self.admin()
        data = {"name": "Test Item", "description": "A product used for testing.", "price": "149.50",
                "stock": "7", "category_id": "1", "image": "placeholder.svg", "is_active": "1"}
        self.assertIn(b"Product added", self.post("/admin/products/add", data, admin).data)
        pid = self.row("SELECT id FROM products WHERE name='Test Item'")[0]
        self.post(f"/admin/products/{pid}/edit", {**data, "name": "Edited Item"}, admin)
        self.assertEqual(self.row("SELECT name, price FROM products WHERE id=?", (pid,))[0], "Edited Item")
        self.post(f"/admin/products/{pid}/stock", {"stock": "99"}, admin)
        self.assertEqual(self.row("SELECT stock FROM products WHERE id=?", (pid,))[0], 99)
        self.post(f"/admin/products/{pid}/toggle", client=admin)
        self.assertEqual(self.client.get(f"/products/{pid}").status_code, 404)
        self.post(f"/admin/products/{pid}/delete", client=admin)
        self.assertIsNone(self.row("SELECT 1 FROM products WHERE id=?", (pid,)))
        bad = self.post("/admin/products/add", {**data, "price": "NaN", "stock": "-1",
                                                 "image": "../app.py"}, admin)
        for text in (b"Price must", b"Stock must", b"valid image"):
            self.assertIn(text, bad.data)


    def test_admin_coupon_management(self):
        admin = self.admin()
        self.assertEqual(admin.get("/admin/coupons").status_code, 200)
        fixed = {"code": "SAVE25", "discount_type": "fixed", "discount_value": "25.50"}
        self.assertIn(b"Coupon created", self.post("/admin/coupons/add", fixed, admin).data)
        coupon = self.row("SELECT * FROM coupons WHERE code='SAVE25'")
        self.assertEqual(coupon["discount_value"], 2550)
        self.assertEqual(coupon["discount_type"], "fixed")

        duplicate = self.post("/admin/coupons/add",
                              {"code": "save25", "discount_type": "percentage", "discount_value": "10"},
                              admin)
        self.assertIn(b"already exists", duplicate.data)
        invalid = self.post("/admin/coupons/add",
                            {"code": "BAD CODE", "discount_type": "percentage", "discount_value": "101"},
                            admin)
        self.assertIn(b"Coupon code must", invalid.data)
        self.assertIn(b"Percentage discount must", invalid.data)

        self.post(f"/admin/coupons/{coupon['id']}/edit",
                  {"code": "SAVE10", "discount_type": "percentage", "discount_value": "10"}, admin)
        updated = self.row("SELECT * FROM coupons WHERE id=?", (coupon["id"],))
        self.assertEqual(updated["code"], "SAVE10")
        self.assertEqual(updated["discount_value"], 10)
        self.post(f"/admin/coupons/{coupon['id']}/toggle", client=admin)
        self.assertEqual(self.row("SELECT is_active FROM coupons WHERE id=?", (coupon["id"],))[0], 0)


    def test_coupon_checkout_applies_discount_to_order_and_payment(self):
        admin = self.admin()
        self.post("/admin/coupons/add",
                  {"code": "TAKE10", "discount_type": "percentage", "discount_value": "10"}, admin)
        self.register()
        self.login()
        self.post("/cart/add/1", {"quantity": "1"})
        applied = self.post("/checkout/coupon/apply", {"coupon_code": "take10"})
        self.assertIn(b"Coupon TAKE10 applied", applied.data)
        subtotal = self.row("SELECT price FROM products WHERE id=1")["price"]
        discount = (subtotal * 10 + 50) // 100
        total = subtotal - discount
        placed = self.post("/checkout", {**ADDRESS, "expected_total": str(total)})
        self.assertIn(b"Your order is placed", placed.data)
        order = self.row("SELECT total, coupon_code, discount FROM orders")
        self.assertEqual(order["total"], total)
        self.assertEqual(order["coupon_code"], "TAKE10")
        self.assertEqual(order["discount"], discount)
        self.assertEqual(self.row("SELECT amount FROM payments")[0], total)
        with self.client.session_transaction() as session:
            self.assertNotIn("coupon_code", session)

    def test_coupon_checkout_rejects_invalid_and_tampered_total(self):
        admin = self.admin()
        self.post("/admin/coupons/add",
                  {"code": "FLAT50", "discount_type": "fixed", "discount_value": "50.00"}, admin)
        self.register()
        self.login()
        self.post("/cart/add/1", {"quantity": "1"})
        invalid = self.post("/checkout/coupon/apply", {"coupon_code": "NOPE"})
        self.assertIn(b"invalid or inactive", invalid.data)
        self.post("/checkout/coupon/apply", {"coupon_code": "FLAT50"})
        tampered = self.post("/checkout", {**ADDRESS, "expected_total": "1"})
        self.assertIn(b"changed", tampered.data)
        self.assertIsNone(self.row("SELECT 1 FROM orders"))

    def test_coupon_discount_is_capped_at_cart_subtotal(self):
        from routes.orders import coupon_discount
        with self.app.app_context():
            self.post("/admin/coupons/add",
                      {"code": "BIGSAVE", "discount_type": "fixed", "discount_value": "99999.00"},
                      self.admin())
            coupon, discount = coupon_discount("BIGSAVE", 1200)
        self.assertEqual(discount, 1200)

    def test_coupon_expiry_and_usage_limit(self):
        from datetime import date, timedelta

        admin = self.admin()
        expired = (date.today() - timedelta(days=1)).isoformat()
        future = (date.today() + timedelta(days=30)).isoformat()
        invalid = self.post("/admin/coupons/add",
                            {"code": "BADLIMIT", "discount_type": "percentage",
                             "discount_value": "10", "usage_limit": "0"}, admin)
        self.assertIn(b"Usage limit must", invalid.data)

        self.post("/admin/coupons/add",
                  {"code": "OLDDEAL", "discount_type": "percentage",
                   "discount_value": "10", "expires_at": expired}, admin)
        self.register()
        self.login()
        self.post("/cart/add/1", {"quantity": "1"})
        rejected = self.post("/checkout/coupon/apply", {"coupon_code": "OLDDEAL"})
        self.assertIn(b"expired", rejected.data)
        self.assertEqual(self.row("SELECT usage_count FROM coupons WHERE code='OLDDEAL'")[0], 0)

        self.post("/admin/coupons/add",
                  {"code": "ONCEONLY", "discount_type": "percentage",
                   "discount_value": "10", "expires_at": future, "usage_limit": "1"}, admin)
        self.post("/checkout/coupon/apply", {"coupon_code": "ONCEONLY"})
        subtotal = self.row("SELECT price FROM products WHERE id=1")[0]
        total = subtotal - (subtotal * 10 + 50) // 100
        placed = self.post("/checkout", {**ADDRESS, "expected_total": str(total)})
        self.assertIn(b"Your order is placed", placed.data)
        self.assertEqual(self.row("SELECT usage_count FROM coupons WHERE code='ONCEONLY'")[0], 1)

        other = self.app.test_client()
        self.register("second@example.com", other)
        self.login("second@example.com", other)
        self.post("/cart/add/1", {"quantity": "1"}, other)
        unavailable = self.post("/checkout/coupon/apply", {"coupon_code": "ONCEONLY"}, other)
        self.assertIn(b"usage limit", unavailable.data.lower())
        self.assertEqual(self.row("SELECT usage_count FROM coupons WHERE code='ONCEONLY'")[0], 1)

    def test_verified_customer_can_create_and_edit_product_review(self):
        self.order(quantity=1, product=1)
        admin = self.admin()
        for status in ("Confirmed", "Shipped", "Out for Delivery", "Delivered"):
            self.post("/admin/orders/1/status", {"status": status}, admin)

        page = self.client.get("/products/1")
        self.assertIn(b"Customer reviews", page.data)
        self.assertIn(b"Write a review", page.data)
        first = self.post("/products/1/reviews", {"rating": "5", "review_text": "Excellent quality and fast delivery."})
        self.assertIn(b"review has been saved", first.data)
        review = self.row("SELECT rating, review_text, order_id FROM product_reviews")
        self.assertEqual(review["rating"], 5)
        self.assertEqual(review["order_id"], 1)

        updated = self.post("/products/1/reviews", {"rating": "4", "review_text": "Good quality and useful product."})
        self.assertIn(b"review has been saved", updated.data)
        self.assertEqual(self.row("SELECT COUNT(*) FROM product_reviews")[0], 1)
        self.assertEqual(self.row("SELECT rating FROM product_reviews")[0], 4)
        product_page = self.client.get("/products/1")
        self.assertIn(b"4.0", product_page.data)
        self.assertIn(b"Good quality and useful product.", product_page.data)

    def test_product_review_requires_delivered_purchase_and_valid_input(self):
        self.register()
        self.login()
        self.post("/cart/add/1", {"quantity": "1"})
        self.post("/checkout", {**ADDRESS, "expected_total": str(self.row("SELECT price FROM products WHERE id=1")[0])})
        blocked = self.post("/products/1/reviews", {"rating": "5", "review_text": "This should not be accepted."})
        self.assertIn(b"delivered purchase", blocked.data)
        self.assertIsNone(self.row("SELECT 1 FROM product_reviews"))

        admin = self.admin()
        for status in ("Confirmed", "Shipped", "Out for Delivery", "Delivered"):
            self.post("/admin/orders/1/status", {"status": status}, admin)
        invalid = self.post("/products/1/reviews", {"rating": "9", "review_text": "Short"})
        self.assertIn(b"Choose a rating", invalid.data)
        self.assertIn(b"10-1000 characters", invalid.data)
        self.assertIsNone(self.row("SELECT 1 FROM product_reviews"))

    def test_product_review_requires_customer_login(self):
        response = self.post("/products/1/reviews", {"rating": "5", "review_text": "Great product indeed."}, follow=False)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])

    def test_admin_orders_sales_and_delivery(self):
        self.order()
        admin = self.admin()
        for url in ("/admin/", "/admin/customers", "/admin/orders", "/admin/orders/1", "/admin/coupons", "/admin/sales"):
            self.assertEqual(admin.get(url).status_code, 200, url)
        self.assertIn(b"not allowed",
                      self.post("/admin/orders/1/status", {"status": "Delivered"}, admin).data)
        for status in ("Confirmed", "Shipped", "Out for Delivery", "Delivered"):
            self.post("/admin/orders/1/status", {"status": status}, admin)
        self.assertEqual(self.row("SELECT status FROM orders")[0], "Delivered")
        self.assertEqual(self.row("SELECT status FROM payments")[0], "Paid")
        self.assertTrue(re.search("₹4,998.00".encode(), admin.get("/admin/sales").data))
        self.assertIn(b"deactivated instead",
                      self.post("/admin/products/1/delete", client=admin).data)


    def test_customer_can_cancel_own_pending_order_and_restore_stock(self):
        self.order(quantity=2)
        self.assertEqual(self.row("SELECT stock FROM products WHERE id=1")[0], 23)
        response = self.post("/orders/1/cancel")
        self.assertIn(b"cancelled successfully", response.data)
        self.assertEqual(self.row("SELECT status FROM orders WHERE id=1")[0], "Cancelled")
        self.assertEqual(self.row("SELECT status FROM payments WHERE order_id=1")[0], "Cancelled")
        self.assertEqual(self.row("SELECT stock FROM products WHERE id=1")[0], 25)
        notice = self.row("SELECT title, message FROM notifications WHERE user_id=2")
        self.assertEqual(notice["title"], "Order cancelled")
        self.assertIn("order #1", notice["message"].lower())

    def test_customer_cannot_cancel_another_customers_order(self):
        self.order(quantity=1)
        other = self.app.test_client()
        self.register("other@example.com", other)
        self.login("other@example.com", other)
        response = self.post("/orders/1/cancel", client=other, follow=False)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.row("SELECT status FROM orders WHERE id=1")[0], "Pending")
        self.assertEqual(self.row("SELECT stock FROM products WHERE id=1")[0], 24)

    def test_customer_cannot_cancel_shipped_or_delivered_order(self):
        self.order(quantity=1)
        admin = self.admin()
        self.post("/admin/orders/1/status", {"status": "Confirmed"}, admin)
        self.post("/admin/orders/1/status", {"status": "Shipped"}, admin)
        response = self.post("/orders/1/cancel")
        self.assertIn(b"can no longer be cancelled", response.data)
        self.assertEqual(self.row("SELECT status FROM orders WHERE id=1")[0], "Shipped")
        self.assertEqual(self.row("SELECT stock FROM products WHERE id=1")[0], 24)

    def test_customer_cancel_route_requires_login(self):
        self.order(quantity=1)
        guest = self.app.test_client()
        response = self.post("/orders/1/cancel", client=guest, follow=False)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])

    def test_cancel_restores_stock(self):
        self.order()
        admin = self.admin()
        self.post("/admin/orders/1/status", {"status": "Cancelled"}, admin)
        self.post("/admin/orders/1/status", {"status": "Cancelled"}, admin)
        self.assertEqual(self.row("SELECT stock FROM products WHERE id=1")[0], 25)

    def test_customer_can_ask_question_and_admin_can_answer(self):
        self.register()
        self.login()
        question = self.post("/products/1/questions", {"question": "Does this product come with a warranty?"})
        self.assertIn(b"Question submitted", question.data)
        saved = self.row("SELECT * FROM product_questions")
        self.assertEqual(saved["question"], "Does this product come with a warranty?")
        self.assertEqual(self.client.get("/products/1").status_code, 200)

        admin = self.admin()
        self.assertEqual(admin.get("/admin/questions").status_code, 200)
        answer = self.post(f"/admin/questions/{saved['id']}/answer",
                           {"answer": "Yes, it includes a one year warranty."}, admin)
        self.assertIn(b"Answer saved", answer.data)
        self.assertIn(b"one year warranty", self.client.get("/products/1").data)

    def test_product_question_validation_and_login(self):
        self.register()
        self.login()
        response = self.post("/products/1/questions", {"question": "Short"})
        self.assertIn(b"10-500 characters", response.data)
        self.assertIsNone(self.row("SELECT 1 FROM product_questions"))
        guest = self.app.test_client()
        response = self.post("/products/1/questions",
                             {"question": "Can you share more product details?"},
                             guest, follow=False)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])


    def test_order_status_creates_customer_notification(self):
        self.order(quantity=1)
        admin = self.admin()
        self.post("/admin/orders/1/status", {"status": "Confirmed"}, admin)
        notice = self.row("SELECT * FROM notifications WHERE user_id = 2")
        self.assertEqual(notice["title"], "Order status updated")
        self.assertIn("Confirmed", notice["message"])
        page = self.client.get("/notifications")
        self.assertIn(b"Notifications", page.data)
        self.assertIn(b"Confirmed", page.data)
        self.assertIn(b"1 unread", page.data)
        self.post(f"/notifications/{notice['id']}/read")
        self.assertEqual(self.row("SELECT is_read FROM notifications WHERE id=?", (notice["id"],))[0], 1)

    def test_question_answer_creates_notification_and_read_all_is_private(self):
        self.register()
        self.login()
        self.post("/products/1/questions", {"question": "Does this product include a warranty?"})
        question = self.row("SELECT id FROM product_questions")
        admin = self.admin()
        self.post(f"/admin/questions/{question['id']}/answer",
                  {"answer": "Yes, it includes a one year warranty."}, admin)
        notice = self.row("SELECT * FROM notifications")
        self.assertIn("question was answered", notice["title"])
        other = self.app.test_client()
        self.assertEqual(other.get("/notifications").status_code, 302)
        self.post("/notifications/read-all")
        self.assertEqual(self.row("SELECT is_read FROM notifications")[0], 1)

    # ---- access control
    def test_access_restrictions(self):
        self.order()
        admin_urls = ("/admin/", "/admin/products", "/admin/products/add", "/admin/orders",
                      "/admin/orders/1", "/admin/customers", "/admin/coupons", "/admin/sales")
        for url in admin_urls:
            self.assertEqual(self.client.get(url).status_code, 403, url)
            self.assertEqual(self.app.test_client().get(url).status_code, 302, url)
        self.assertEqual(self.post("/admin/products/1/delete").status_code, 403)
        self.assertEqual(self.post("/admin/orders/1/status", {"status": "Confirmed"}).status_code, 403)

        other = self.app.test_client()
        self.register("ravi@example.com", other)
        self.login("ravi@example.com", other)
        self.assertEqual(other.get("/orders/1").status_code, 404)
        self.assertEqual(other.get("/orders/1/confirmation").status_code, 404)

        # admin and customer logins are not interchangeable
        fresh = self.app.test_client()
        self.assertIn(b"Invalid", self.post(
            "/login", {"email": "admin@shopease.com", "password": "Admin@123"}, fresh).data)
        self.assertIn(b"Invalid administrator", self.post(
            "/admin/login", {"email": "asha@example.com", "password": "Secret123"}, fresh).data)


    def test_admin_can_export_sales_csv_and_customers_cannot(self):
        self.order(quantity=1)
        guest_response = self.client.get("/admin/sales/export")
        self.assertEqual(guest_response.status_code, 403)

        response = self.admin().get("/admin/sales/export")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response.content_type)
        self.assertIn("attachment; filename=shopease-sales.csv",
                      response.headers["Content-Disposition"])
        lines = response.get_data(as_text=True).splitlines()
        self.assertEqual(lines[0],
                         "Order ID,Date,Customer,Email,Status,Total (paise),Discount (paise),Coupon")
        self.assertIn("asha@example.com", lines[1])
        self.assertIn("Pending", lines[1])

    def test_csrf_and_open_redirect(self):
        self.register()
        self.assertEqual(self.client.post("/login", data={}).status_code, 400)
        response = self.post("/login?next=//evil.example", {"email": "asha@example.com",
                                                          "password": "Secret123"}, follow=False)
        self.assertEqual(response.headers["Location"], "/")


    def test_admin_can_hide_and_restore_product_reviews(self):
        self.order(quantity=1, product=1)
        admin = self.admin()
        for status in ("Confirmed", "Shipped", "Out for Delivery", "Delivered"):
            self.post("/admin/orders/1/status", {"status": status}, admin)
        self.post("/products/1/reviews", {
            "rating": "5", "review_text": "A review used to verify moderation."
        })
        review = self.row("SELECT id, is_visible FROM product_reviews")
        self.assertEqual(review["is_visible"], 1)

        listing = admin.get("/admin/reviews")
        self.assertEqual(listing.status_code, 200)
        self.assertIn(b"A review used to verify moderation.", listing.data)
        hidden = self.post(f"/admin/reviews/{review['id']}/visibility", client=admin)
        self.assertIn(b"hidden", hidden.data.lower())
        self.assertEqual(self.row(
            "SELECT is_visible FROM product_reviews WHERE id=?", (review["id"],)
        )[0], 0)
        hidden_page = self.client.get("/products/1").data
        self.assertIn(b"No reviews yet. Be the first verified customer", hidden_page)

        restored = self.post(f"/admin/reviews/{review['id']}/visibility", client=admin)
        self.assertIn(b"visible", restored.data.lower())
        self.assertEqual(self.row(
            "SELECT is_visible FROM product_reviews WHERE id=?", (review["id"],)
        )[0], 1)
        self.assertIn(b"A review used to verify moderation.", self.client.get("/products/1").data)

    def test_review_moderation_requires_admin_and_existing_review(self):
        self.register()
        self.login()
        self.assertEqual(self.client.get("/admin/reviews").status_code, 403)
        self.assertEqual(self.post("/admin/reviews/999/visibility").status_code, 403)
        guest = self.app.test_client()
        self.assertEqual(guest.get("/admin/reviews").status_code, 302)
        admin = self.admin()
        self.assertEqual(self.post("/admin/reviews/999/visibility", client=admin).status_code, 404)


    def test_customer_login_rate_limit_and_successful_reset(self):
        self.register()
        for attempt in range(4):
            response = self.post("/login", {"email": "asha@example.com", "password": "wrong"})
            self.assertEqual(response.status_code, 200, f"attempt {attempt + 1}")
        blocked = self.post("/login", {"email": "asha@example.com", "password": "wrong"})
        self.assertEqual(blocked.status_code, 429)
        self.assertIn("Retry-After", blocked.headers)
        self.assertIn(b"Too many failed login attempts", blocked.data)

    def test_successful_customer_login_clears_failed_attempts(self):
        self.register()
        for _ in range(3):
            self.post("/login", {"email": "asha@example.com", "password": "wrong"})
        self.assertEqual(self.row("SELECT attempts FROM login_attempts")[0], 3)
        success = self.post("/login", {"email": "asha@example.com", "password": "Secret123"})
        self.assertIn(b"Welcome back", success.data)
        self.assertIsNone(self.row("SELECT 1 FROM login_attempts"))

    def test_login_rate_limit_window_expires(self):
        from utils.login_limiter import login_limit_key, record_failed_login, retry_after
        with self.app.app_context():
            key = login_limit_key("customer", "127.0.0.1")
            for _ in range(5):
                record_failed_login(key, now=1000)
            self.assertGreater(retry_after(key, now=1001), 0)
            self.assertEqual(retry_after(key, now=1000 + 15 * 60 + 1), 0)
            record_failed_login(key, now=1000 + 15 * 60 + 1)
            self.assertEqual(self.row("SELECT attempts FROM login_attempts")[0], 1)

    def test_admin_login_rate_limit(self):
        admin_client = self.app.test_client()
        for attempt in range(4):
            response = self.post("/admin/login", {
                "email": "admin@shopease.com", "password": "wrong"
            }, admin_client)
            self.assertEqual(response.status_code, 200, f"attempt {attempt + 1}")
        blocked = self.post("/admin/login", {
            "email": "admin@shopease.com", "password": "wrong"
        }, admin_client)
        self.assertEqual(blocked.status_code, 429)
        self.assertIn("Retry-After", blocked.headers)


    def test_admin_can_export_customer_csv_and_customers_cannot(self):
        guest = self.app.test_client()
        self.assertEqual(guest.get("/admin/customers/export").status_code, 302)

        self.register()
        self.login()
        self.assertEqual(self.client.get("/admin/customers/export").status_code, 403)

        response = self.admin().get("/admin/customers/export")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response.content_type)
        self.assertIn("attachment; filename=shopease-customers.csv",
                      response.headers["Content-Disposition"])
        csv_text = response.get_data(as_text=True)
        self.assertIn("Customer ID,Name,Email,Phone,Joined,Order Count", csv_text)
        self.assertIn("asha@example.com", csv_text)
        self.assertIn("Asha", csv_text)

    def test_customer_csv_escapes_spreadsheet_formulas(self):
        self.register()
        with self.app.app_context():
            from database.db import execute
            execute("UPDATE users SET name = ? WHERE email = ?",
                    ("=1+1", "asha@example.com"))
        csv_text = self.admin().get("/admin/customers/export").get_data(as_text=True)
        self.assertIn("'=1+1", csv_text)

    def test_customer_can_clear_their_wishlist(self):
        self.register()
        self.login()
        self.post("/wishlist/add/1")
        self.post("/wishlist/add/2")
        self.assertEqual(self.row("SELECT COUNT(*) FROM wishlist")[0], 2)

        response = self.post("/wishlist/clear")
        self.assertIn(b"Removed 2 item(s)", response.data)
        self.assertEqual(self.row("SELECT COUNT(*) FROM wishlist")[0], 0)
        self.assertIn(b"Your wishlist is empty", self.client.get("/wishlist/").data)

    def test_clearing_wishlist_does_not_affect_another_customer(self):
        self.register()
        self.login()
        self.post("/wishlist/add/1")

        other = self.app.test_client()
        self.register("ravi@example.com", other)
        self.login("ravi@example.com", other)
        self.post("/wishlist/add/2", client=other)

        self.post("/wishlist/clear")
        rows = self.row("SELECT user_id, product_id FROM wishlist")
        self.assertEqual(rows["product_id"], 2)
        self.assertEqual(rows["user_id"], 3)

    def test_wishlist_clear_requires_customer_login(self):
        response = self.post("/wishlist/clear", client=self.app.test_client(), follow=False)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])
    def test_admin_can_export_product_inventory_csv(self):
        guest = self.app.test_client()
        response = guest.get("/admin/products/export")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])

        customer = self.app.test_client()
        self.register(client=customer)
        self.login(client=customer)
        self.assertEqual(customer.get("/admin/products/export").status_code, 403)

        response = self.admin().get("/admin/products/export")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response.content_type)
        self.assertIn("attachment; filename=shopease-inventory.csv",
                      response.headers["Content-Disposition"])
        lines = response.get_data(as_text=True).splitlines()
        self.assertEqual(
            lines[0],
            "Product ID,Product,Category,Price (INR),Stock,Discount (%),Status"
        )
        self.assertIn("Yoga Mat", response.get_data(as_text=True))
        self.assertIn("Active", response.get_data(as_text=True))

    def test_inventory_csv_escapes_spreadsheet_formulas(self):
        admin = self.admin()
        with self.app.app_context():
            from database.db import execute
            execute("UPDATE products SET name = ? WHERE id = ?", ("=1+1", 1))
        response = admin.get("/admin/products/export")
        self.assertEqual(response.status_code, 200)
        self.assertIn("'=1+1", response.get_data(as_text=True))










    def test_admin_can_search_orders_by_customer_and_order_id(self):
        self.order(quantity=1)
        admin = self.admin()

        by_customer = admin.get("/admin/orders?q=Asha")
        self.assertIn(b"#1", by_customer.data)
        self.assertIn(b"Asha", by_customer.data)

        by_order_id = admin.get("/admin/orders?q=1")
        self.assertIn(b"#1", by_order_id.data)

        no_match = admin.get("/admin/orders?q=not-found")
        self.assertIn(b"No orders found", no_match.data)
        self.assertNotIn(b"#1", no_match.data)

    def test_order_search_preserves_status_filter(self):
        self.order(quantity=1)
        admin = self.admin()
        response = admin.get("/admin/orders?status=Pending&q=Asha")
        self.assertIn(b"#1", response.data)
        self.assertIn(b"Pending", response.data)
        empty = admin.get("/admin/orders?status=Cancelled&q=Asha")
        self.assertIn(b"No orders found", empty.data)




    def test_admin_can_search_customers_by_name_email_and_phone(self):
        self.register("asha@example.com")
        self.register("ravi@example.com")
        with self.app.app_context():
            from database.db import execute
            execute("UPDATE users SET name = ?, phone = ? WHERE email = ?",
                    ("Ravi Kumar", "9123456780", "ravi@example.com"))

        admin = self.admin()
        by_name = admin.get("/admin/customers?q=Ravi")
        self.assertIn(b"ravi@example.com", by_name.data)
        self.assertNotIn(b"asha@example.com", by_name.data)

        by_email = admin.get("/admin/customers?q=asha%40example.com")
        self.assertIn(b"asha@example.com", by_email.data)
        self.assertNotIn(b"ravi@example.com", by_email.data)

        by_phone = admin.get("/admin/customers?q=9123456780")
        self.assertIn(b"ravi@example.com", by_phone.data)
        self.assertNotIn(b"asha@example.com", by_phone.data)

    def test_customer_search_treats_like_wildcards_as_literal_text(self):
        self.register("asha@example.com")
        admin = self.admin()
        response = admin.get("/admin/customers?q=%25")
        self.assertIn(b"No customers match this search", response.data)
        self.assertNotIn(b"asha@example.com", response.data)


    def test_admin_order_date_filters_apply_inclusive_range(self):
        self.order(quantity=1)
        first = self.row("SELECT created_at FROM orders WHERE id = 1")["created_at"]
        self.order(quantity=1)
        second = self.row("SELECT created_at FROM orders WHERE id = 2")["created_at"]
        admin = self.admin()

        response = admin.get(f"/admin/orders?from_date={first[:10]}&to_date={first[:10]}")
        self.assertIn(b"#1", response.data)
        self.assertNotIn(b"#2", response.data)

        response = admin.get(f"/admin/orders?from_date={second[:10]}&to_date={second[:10]}")
        self.assertIn(b"#2", response.data)

    def test_admin_order_date_filters_combine_with_status_and_search(self):
        self.order(quantity=1)
        created = self.row("SELECT created_at FROM orders WHERE id = 1")["created_at"][:10]
        admin = self.admin()
        response = admin.get(
            f"/admin/orders?status=Pending&q=Asha&from_date={created}&to_date={created}"
        )
        self.assertIn(b"#1", response.data)
        self.assertIn(b"Pending", response.data)
        empty = admin.get(
            f"/admin/orders?status=Cancelled&q=Asha&from_date={created}&to_date={created}"
        )
        self.assertIn(b"No orders found", empty.data)



    def test_invalid_or_reversed_order_date_filters_are_ignored_safely(self):
        self.order(quantity=1)
        admin = self.admin()

        invalid = admin.get("/admin/orders?from_date=2026-02-30&to_date=2026-03-01")
        self.assertEqual(invalid.status_code, 200)
        self.assertIn(b"Enter valid order date filters", invalid.data)
        self.assertIn(b"#1", invalid.data)

        reversed_range = admin.get("/admin/orders?from_date=2026-12-31&to_date=2026-01-01")
        self.assertEqual(reversed_range.status_code, 200)
        self.assertIn(b"Enter valid order date filters", reversed_range.data)
        self.assertIn(b"#1", reversed_range.data)

    def test_order_date_filter_values_are_preserved_in_form(self):
        self.order(quantity=1)
        created = self.row("SELECT created_at FROM orders WHERE id = 1")["created_at"][:10]
        response = self.admin().get(f"/admin/orders?from_date={created}&to_date={created}")
        self.assertIn(f'value="{created}"'.encode(), response.data)
        self.assertIn(b"Clear dates", response.data)



    def test_admin_order_date_filter_supports_open_ended_ranges(self):
        self.order(quantity=1)
        created = self.row("SELECT created_at FROM orders WHERE id = 1")["created_at"][:10]
        admin = self.admin()

        from_only = admin.get(f"/admin/orders?from_date={created}")
        self.assertIn(b"#1", from_only.data)
        to_only = admin.get(f"/admin/orders?to_date={created}")
        self.assertIn(b"#1", to_only.data)




    def test_admin_sales_date_filters_scope_all_report_sections(self):
        self.order(quantity=1)
        first = self.row("SELECT created_at FROM orders WHERE id = 1")["created_at"][:10]
        self.order(quantity=1)
        admin = self.admin()

        response = admin.get(f"/admin/sales?from_date={first}&to_date={first}")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Orders (not cancelled)", response.data)
        self.assertIn(first.encode(), response.data)
=======
    def test_admin_can_export_orders_csv_and_guests_cannot(self):
        self.order(quantity=1)
        guest = self.app.test_client()
        self.assertEqual(guest.get("/admin/orders/export").status_code, 302)

        response = self.admin().get("/admin/orders/export")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response.content_type)
        self.assertIn("attachment; filename=shopease-orders.csv",
                      response.headers["Content-Disposition"])
        rows = response.get_data(as_text=True).splitlines()
        self.assertEqual(
            rows[0],
            "Order ID,Date,Customer,Email,Status,Total (paise),Discount (paise),Coupon"
        )
        self.assertIn("asha@example.com", rows[1])
        self.assertIn("Pending", rows[1])

    def test_admin_order_export_uses_the_same_status_and_customer_filters(self):
        self.order(quantity=1)
        admin = self.admin()
        pending = admin.get("/admin/orders/export?status=Pending&q=asha")
        self.assertIn("asha@example.com", pending.get_data(as_text=True))
        cancelled = admin.get("/admin/orders/export?status=Cancelled&q=asha")
        self.assertEqual(
            cancelled.get_data(as_text=True).splitlines(),
            ["Order ID,Date,Customer,Email,Status,Total (paise),Discount (paise),Coupon"]
        )

    def test_admin_order_export_applies_inclusive_date_filters(self):
        self.order(quantity=1)
        created = self.row("SELECT created_at FROM orders WHERE id = 1")["created_at"][:10]
        response = self.admin().get(
            f"/admin/orders/export?from_date={created}&to_date={created}"
        )
        self.assertIn("asha@example.com", response.get_data(as_text=True))

    def test_admin_order_export_escapes_spreadsheet_formulas(self):
        self.order(quantity=1)
        with self.app.app_context():
            from database.db import execute
            execute("UPDATE users SET name = ? WHERE email = ?",
                    ("=1+1", "asha@example.com"))
        csv_text = self.admin().get("/admin/orders/export").get_data(as_text=True)
        self.assertIn("'=1+1", csv_text)



    def test_order_export_preserves_search_and_date_filter_validation(self):
        self.order(quantity=1)
        admin = self.admin()
        created = self.row("SELECT created_at FROM orders WHERE id = 1")["created_at"][:10]

        valid = admin.get(f"/admin/orders/export?q=asha&from_date={created}&to_date={created}")
        self.assertIn("asha@example.com", valid.get_data(as_text=True))

        invalid = admin.get("/admin/orders/export?from_date=2026-02-30&to_date=2026-03-01")
        self.assertEqual(invalid.status_code, 200)
        self.assertIn("asha@example.com", invalid.get_data(as_text=True))



    def test_admin_orders_paginate_and_preserve_filters(self):
        for _ in range(22):
            self.order(quantity=1)
        admin = self.admin()

        first = admin.get("/admin/orders?status=Pending&q=Asha")
        self.assertEqual(first.status_code, 200)
        self.assertIn(b"Page 1 of 2", first.data)
        self.assertIn(b"Showing 20 of 22 orders", first.data)
        self.assertIn(b"page=2", first.data)
        self.assertIn(b"status=Pending", first.data)
        self.assertIn(b"q=Asha", first.data)

        second = admin.get("/admin/orders?status=Pending&q=Asha&page=2")
        self.assertIn(b"Page 2 of 2", second.data)
        self.assertIn(b"#2", second.data)
        self.assertNotIn(b"#22", second.data)

    def test_admin_order_pagination_clamps_invalid_and_out_of_range_pages(self):
        self.order(quantity=1)
        admin = self.admin()

        invalid = admin.get("/admin/orders?page=not-a-number")
        self.assertEqual(invalid.status_code, 200)
        self.assertIn(b"Page 1 of 1", invalid.data)

        out_of_range = admin.get("/admin/orders?page=999999")
        self.assertEqual(out_of_range.status_code, 200)
        self.assertIn(b"Page 1 of 1", out_of_range.data)
=======


    def test_admin_customer_directory_paginates_results(self):
        from werkzeug.security import generate_password_hash
        with self.app.app_context():
            from database.db import execute
            password = generate_password_hash("Secret123")
            for number in range(25):
                execute(
                    "INSERT INTO users (name, email, phone, password_hash, role) "
                    "VALUES (?, ?, ?, ?, 'customer')",
                    (f"Customer {number:02d}", f"customer{number:02d}@example.com",
                     f"90000000{number:02d}", password),
                )
        admin = self.admin()
        first = admin.get("/admin/customers")
        second = admin.get("/admin/customers?page=2")
        self.assertEqual(first.status_code, 200)
        self.assertIn(b"page=2", first.data)
        self.assertIn(b"Showing page 1 of 2", first.data)
        self.assertIn(b"Showing page 2 of 2", second.data)
        self.assertIn(b"customer00@example.com", second.data)



    def test_admin_customer_pagination_preserves_search_and_clamps_page(self):
        from werkzeug.security import generate_password_hash
        with self.app.app_context():
            from database.db import execute
            password = generate_password_hash("Secret123")
            for number in range(22):
                execute(
                    "INSERT INTO users (name, email, phone, password_hash, role) "
                    "VALUES (?, ?, ?, ?, 'customer')",
                    (f"Example Customer {number:02d}", f"example{number:02d}@mail.test",
                     f"91111111{number:02d}", password),
                )
        admin = self.admin()
        response = admin.get("/admin/customers?q=Example&page=2")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"q=Example", response.data)
        self.assertIn(b"Showing page 2 of 2", response.data)
        out_of_range = admin.get("/admin/customers?q=Example&page=999")
        self.assertEqual(out_of_range.status_code, 200)
        self.assertIn(b"Showing page 2 of 2", out_of_range.data)
=======

    def test_notification_inbox_filters_unread_and_read_items(self):
        self.register()
        user_id = self.row("SELECT id FROM users WHERE email = ?", ("asha@example.com",))["id"]
        with self.app.app_context():
            from database.db import execute
            execute("INSERT INTO notifications (user_id, title, message, is_read) VALUES (?, ?, ?, 0)",
                    (user_id, "Unread notice", "Please review this update."))
            execute("INSERT INTO notifications (user_id, title, message, is_read) VALUES (?, ?, ?, 1)",
                    (user_id, "Read notice", "This update was already read."))
        client = self.app.test_client()
        self.login(client=client)

        unread = client.get("/notifications?view=unread")
        self.assertIn(b"Unread notice", unread.data)
        self.assertNotIn(b"Read notice", unread.data)
        read = client.get("/notifications?view=read")
        self.assertIn(b"Read notice", read.data)
        self.assertNotIn(b"Unread notice", read.data)
        all_items = client.get("/notifications")
        self.assertIn(b"Unread notice", all_items.data)
        self.assertIn(b"Read notice", all_items.data)



    def test_notification_filter_defaults_to_all_for_invalid_values(self):
        self.register()
        user_id = self.row("SELECT id FROM users WHERE email = ?", ("asha@example.com",))["id"]
        with self.app.app_context():
            from database.db import execute
            execute("INSERT INTO notifications (user_id, title, message) VALUES (?, ?, ?)",
                    (user_id, "Private notice", "Only this customer should see it."))
        client = self.app.test_client()
        self.login(client=client)
        invalid = client.get("/notifications?view=unexpected")
        self.assertEqual(invalid.status_code, 200)
        self.assertIn(b"Private notice", invalid.data)
        self.assertIn(b"All", invalid.data)

    def test_notification_filter_does_not_expose_another_customers_items(self):
        self.register()
        owner_id = self.row("SELECT id FROM users WHERE email = ?", ("asha@example.com",))["id"]
        with self.app.app_context():
            from database.db import execute
            execute("INSERT INTO notifications (user_id, title, message) VALUES (?, ?, ?)",
                    (owner_id, "Asha private notice", "Private message."))
        other = self.app.test_client()
        self.register("other@example.com", client=other)
        self.login("other@example.com", client=other)
        response = other.get("/notifications?view=all")
        self.assertNotIn(b"Asha private notice", response.data)
=======

    def test_customer_order_history_filters_by_status_and_order_number(self):
        self.order(quantity=1)
        self.order(quantity=2)
        with self.app.app_context():
            from database.db import execute
            execute("UPDATE orders SET status = 'Delivered' WHERE id = 1")
        client = self.app.test_client()
        self.login(client=client)

        delivered = client.get("/orders?status=Delivered")
        self.assertIn(b"#1", delivered.data)
        self.assertNotIn(b"#2", delivered.data)

        by_number = client.get("/orders?q=2")
        self.assertIn(b"#2", by_number.data)
        self.assertNotIn(b"#1", by_number.data)

    def test_customer_order_history_combines_filters_and_can_clear_them(self):
        self.order(quantity=1)
        with self.app.app_context():
            from database.db import execute
            execute("UPDATE orders SET status = 'Delivered' WHERE id = 1")
        client = self.app.test_client()
        self.login(client=client)

        filtered = client.get("/orders?status=Delivered&q=1")
        self.assertIn(b"#1", filtered.data)
        self.assertIn(b"Clear", filtered.data)

        no_match = client.get("/orders?status=Cancelled&q=1")
        self.assertIn(b"No orders match these filters", no_match.data)

        cleared = client.get("/orders")
        self.assertIn(b"#1", cleared.data)

    def test_customer_order_history_ignores_invalid_filter_values(self):
        self.order(quantity=1)
        client = self.app.test_client()
        self.login(client=client)
        response = client.get("/orders?status=Unknown&q=not-a-number")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"#1", response.data)



    def test_customer_order_history_is_private_and_handles_oversized_ids(self):
        self.order(quantity=1)
        first = self.app.test_client()
        self.login(client=first)
        own = first.get("/orders")
        self.assertIn(b"#1", own.data)

        other = self.app.test_client()
        self.register("other@example.com", client=other)
        self.login("other@example.com", client=other)
        hidden = other.get("/orders?q=1")
        self.assertEqual(hidden.status_code, 200)
        self.assertIn(b"No orders match these filters", hidden.data)
        oversized = other.get("/orders?q=99999999999999999999")
        self.assertEqual(oversized.status_code, 200)
        self.assertIn(b"No orders match these filters", oversized.data)
=======
    def test_admin_sales_date_filter_limits_report_to_selected_day(self):
        self.order(quantity=1)
        first_date = self.row("SELECT created_at FROM orders WHERE id = 1")["created_at"][:10]
        self.order(quantity=1)
        admin = self.admin()
        response = admin.get(
            f"/admin/sales?from_date={first_date}&to_date={first_date}"
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(first_date.encode(), response.data)
        self.assertIn(b"Apply dates", response.data)


    def test_admin_sales_date_filter_rejects_invalid_and_reversed_ranges(self):
        self.order(quantity=1)
        admin = self.admin()
        invalid = admin.get("/admin/sales?from_date=2026-02-30&to_date=2026-03-01")
        self.assertEqual(invalid.status_code, 200)
        self.assertIn(b"Enter valid sales dates", invalid.data)
        reversed_range = admin.get("/admin/sales?from_date=2026-12-31&to_date=2026-01-01")
        self.assertEqual(reversed_range.status_code, 200)
        self.assertIn(b"Enter valid sales dates", reversed_range.data)


    def test_admin_sales_csv_export_obeys_date_range(self):
=======
    def test_admin_sales_csv_export_uses_selected_date_range(self):

        self.order(quantity=1)
        created = self.row("SELECT created_at FROM orders WHERE id = 1")["created_at"][:10]
        response = self.admin().get(
            f"/admin/sales/export?from_date={created}&to_date={created}"
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response.content_type)
        self.assertIn("asha@example.com", response.get_data(as_text=True))


=======
    def test_admin_sales_date_filter_supports_one_sided_ranges(self):
        self.order(quantity=1)
        created = self.row("SELECT created_at FROM orders WHERE id = 1")["created_at"][:10]
        admin = self.admin()
        self.assertEqual(admin.get(f"/admin/sales?from_date={created}").status_code, 200)
        self.assertEqual(admin.get(f"/admin/sales?to_date={created}").status_code, 200)




if __name__ == "__main__":
    unittest.main()
