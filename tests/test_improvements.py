"""Regression tests for the Improvement & Optimization tasks."""
import re
import unittest

import test_app
from database.db import execute

ADDRESS = test_app.ADDRESS


class ImprovementTest(unittest.TestCase):
    setUp = test_app.ShopEaseTest.setUp
    tearDown = test_app.ShopEaseTest.tearDown
    token = test_app.ShopEaseTest.token
    post = test_app.ShopEaseTest.post
    row = test_app.ShopEaseTest.row
    register = test_app.ShopEaseTest.register
    login = test_app.ShopEaseTest.login
    admin = test_app.ShopEaseTest.admin

    def shopper(self):
        self.register()
        self.login()

    def sql(self, statement, params=()):
        with self.app.app_context():
            execute(statement, params)

class CartQuantityTest(ImprovementTest):
    def test_update_rejects_bad_values_and_missing_lines(self):
        self.shopper()
        self.post("/cart/add/1", {"quantity": "2"})
        for bad in ("0", "-1", "1.5", "abc", "11"):
            self.assertIn(b"whole number from 1 to", self.post("/cart/update/1", {"quantity": bad}).data)
        self.assertEqual(self.row("SELECT quantity FROM cart_items")[0], 2)
        self.assertIn(b"no longer in your cart", self.post("/cart/update/2", {"quantity": "1"}).data)
        self.assertIn(b"not available", self.post("/cart/update/12", {"quantity": "1"}).data)

class CartStockTest(ImprovementTest):
    def test_no_route_can_put_more_than_stock_in_the_cart(self):
        self.shopper()
        self.sql("UPDATE products SET stock = 2 WHERE id = 1")
        self.post("/cart/add/1", {"quantity": "2"})
        self.assertIn(b"at most 2", self.post("/cart/add/1", {"quantity": "1"}).data)
        self.post("/wishlist/add/1")
        self.assertIn(b"at most 2", self.post("/wishlist/move-to-cart/1").data)
        self.assertEqual(self.row("SELECT quantity FROM cart_items")[0], 2)
        self.assertIsNotNone(self.row("SELECT 1 FROM wishlist"))

class UnavailableCartTest(ImprovementTest):
    def test_unavailable_lines_are_excluded_and_removable(self):
        self.shopper()
        self.post("/cart/add/1", {"quantity": "1"})
        self.post("/cart/add/4", {"quantity": "1"})
        self.sql("UPDATE products SET is_active = 0 WHERE id = 1")
        page = self.client.get("/cart/").data.decode()
        self.assertIn("not counted in the total", page)
        self.assertIn("<span>Total</span><strong>\u20b9499.00</strong>", page)
        self.post("/cart/remove-unavailable")
        self.assertEqual(self.row("SELECT COUNT(*) FROM cart_items")[0], 1)

class ServerTotalTest(ImprovementTest):
    def test_forged_price_fields_cannot_change_the_order_total(self):
        self.shopper()
        self.post("/cart/add/1", {"quantity": "2", "price": "1", "total": "1"})
        forged = {**ADDRESS, "expected_total": "1", "total": "1", "price": "1"}
        self.assertIn(b"Prices or quantities changed", self.post("/checkout", forged).data)
        self.assertEqual(self.row("SELECT COUNT(*) FROM orders")[0], 0)
        self.post("/checkout", {**ADDRESS, "expected_total": "499800", "total": "1"})
        self.assertEqual(self.row("SELECT total FROM orders")[0], 499800)

class ClearCartTest(ImprovementTest):
    def test_clear_cart_shows_empty_state_and_keeps_other_carts(self):
        other = self.app.test_client()
        self.register("ravi@example.com", other)
        self.login("ravi@example.com", other)
        self.post("/cart/add/1", {"quantity": "1"}, other)
        self.shopper()
        self.post("/cart/add/4", {"quantity": "1"})
        self.assertIn(b"data-confirm", self.client.get("/cart/").data)
        self.assertIn(b"Your cart is empty", self.post("/cart/clear").data)
        self.assertEqual(self.row("SELECT COUNT(*) FROM cart_items")[0], 1)

class CheckoutValidationTest(ImprovementTest):
    def test_each_bad_field_gets_its_own_message(self):
        self.shopper()
        self.post("/cart/add/1", {"quantity": "1"})
        page = self.post("/checkout", {**ADDRESS, "full_name": "", "city": "12345",
                                       "pincode": "12", "expected_total": "249900"}).data.decode()
        for message in ("Full name is required.", "City must contain letters.",
                        "Enter a valid 6-digit PIN code."):
            self.assertIn(message, page)
        self.assertIn('id="city-error"', page)
        self.assertEqual(self.row("SELECT COUNT(*) FROM orders")[0], 0)

class DuplicateOrderTest(ImprovementTest):
    def test_resubmitting_the_same_checkout_page_creates_one_order(self):
        self.shopper()
        self.post("/cart/add/1", {"quantity": "1"})
        page = self.client.get("/checkout").data.decode()
        token = re.search(r'name="checkout_token" value="([^"]+)"', page).group(1)
        data = {**ADDRESS, "expected_total": "249900", "checkout_token": token}
        self.post("/checkout", data)
        self.assertIn(b"already placed", self.post("/checkout", data).data)
        self.assertEqual(self.row("SELECT COUNT(*) FROM orders")[0], 1)
        self.assertEqual(self.row("SELECT stock FROM products WHERE id = 1")[0], 24)

class OrderOwnershipTest(ImprovementTest):
    def test_other_customers_cannot_see_an_order_anywhere(self):
        self.shopper()
        self.post("/cart/add/1", {"quantity": "1"})
        self.post("/checkout", {**ADDRESS, "expected_total": "249900"})
        other = self.app.test_client()
        self.register("ravi@example.com", other)
        self.login("ravi@example.com", other)
        for path in ("/orders/1", "/orders/1/invoice", "/orders/1/confirmation"):
            self.assertEqual(other.get(path).status_code, 404, path)
            self.assertEqual(self.client.get(path).status_code, 200, path)
        self.assertIn(b"You have no orders yet", other.get("/orders").data)

PRODUCT = {"name": "Steel Bottle", "description": "Keeps water cold for hours.", "price": "450",
           "stock": "5", "category_id": "1", "image": "mug.svg", "discount_percent": "0"}


class ProductFormTest(ImprovementTest):
    def test_field_errors_and_duplicate_names(self):
        admin = self.admin()
        page = self.post("/admin/products/add", {**PRODUCT, "name": "12345", "description": "x"}, admin).data
        self.assertIn(b"Name must contain letters.", page)
        self.assertIn(b'id="name-error"', page)
        self.assertIn(b"already has this name",
                      self.post("/admin/products/add", {**PRODUCT, "name": "smart watch"}, admin).data)
        self.assertIn(b"Product added", self.post("/admin/products/add", PRODUCT, admin).data)

class InvalidValueTest(ImprovementTest):
    def test_backend_rejects_negative_and_disguised_numbers(self):
        admin = self.admin()
        before = tuple(self.row("SELECT price, stock FROM products WHERE id = 1"))
        for field, bad in (("price", "-5"), ("price", "1e3"), ("price", "1_000"), ("price", "NaN"),
                           ("stock", "-1"), ("discount_percent", "-10"), ("discount_percent", "101")):
            form = {**PRODUCT, "name": "Wireless Headphones", field: bad}
            self.assertNotIn(b"Product updated", self.post("/admin/products/1/edit", form, admin).data, bad)
        self.post("/admin/products/1/stock", {"stock": "-3"}, admin)
        self.assertEqual(tuple(self.row("SELECT price, stock FROM products WHERE id = 1")), before)

class InventoryViewTest(ImprovementTest):
    def test_filters_and_search(self):
        admin = self.admin()
        out = admin.get("/admin/products?view=out").data
        self.assertIn(b"Training Football", out)
        self.assertNotIn(b"Smart Watch", out)
        self.assertIn(b"Smart Watch", admin.get("/admin/products?q=smart").data)
        self.assertIn(b"No products match", admin.get("/admin/products?q=zzz").data)


class ProductPaginationTest(ImprovementTest):
    def test_product_list_paginates_and_preserves_view_and_search(self):
        from werkzeug.security import generate_password_hash
        with self.app.app_context():
            from database.db import execute
            for number in range(22):
                execute(
                    "INSERT INTO products (category_id, name, description, price, stock, image, is_active, discount_percent) "
                    "VALUES (1, ?, ?, 1000, 8, 'mug.svg', 1, 0)",
                    (f"Pagination Item {number:02d}", "A product created for pagination coverage."),
                )
        admin = self.admin()
        first = admin.get("/admin/products?view=active&q=Pagination")
        self.assertIn(b"Page 1 of 2", first.data)
        self.assertIn(b"Showing 20 of 22 matching products", first.data)
        self.assertIn(b"view=active", first.data)
        self.assertIn(b"q=Pagination", first.data)

        second = admin.get("/admin/products?view=active&q=Pagination&page=2")
        self.assertIn(b"Page 2 of 2", second.data)
        self.assertIn(b"Pagination Item 00", second.data)
        self.assertNotIn(b"Pagination Item 21", second.data)

    def test_product_pagination_clamps_invalid_and_out_of_range_pages(self):
        admin = self.admin()
        invalid = admin.get("/admin/products?page=invalid")
        self.assertIn(b"Page 1 of 1", invalid.data)
        out_of_range = admin.get("/admin/products?page=999999")
        self.assertIn(b"Page 1 of 1", out_of_range.data)
=======
class InventoryExportFilterTest(ImprovementTest):
    def test_inventory_export_obeys_stock_view_filter(self):
        admin = self.admin()
        response = admin.get("/admin/products/export?view=out")
        self.assertEqual(response.status_code, 200)
        csv_text = response.get_data(as_text=True)
        self.assertIn("Training Football", csv_text)
        self.assertNotIn("Smart Watch", csv_text)

    def test_inventory_export_combines_view_and_name_search(self):
        admin = self.admin()
        response = admin.get("/admin/products/export?view=out&q=Training")
        csv_text = response.get_data(as_text=True)
        self.assertIn("Training Football", csv_text)
        self.assertNotIn("Smart Watch", csv_text)
        empty = admin.get("/admin/products/export?view=out&q=Smart")
        self.assertEqual(
            empty.get_data(as_text=True).splitlines(),
            ["Product ID,Product,Category,Price (INR),Stock,Discount (%),Status"],
        )



class CustomerEmailProfileTest(ImprovementTest):
    def test_customer_can_update_email_and_duplicate_is_rejected(self):
        self.shopper()
        page = self.post("/profile", {"action": "details", "name": "Test Shopper",
                                      "email": "NEW@example.com", "phone": "9876543210"})
        self.assertIn(b"Profile updated", page.data)
        self.assertEqual(self.row("SELECT email FROM users WHERE id = 1")[0], "new@example.com")
        other = self.app.test_client()
        self.register("other@example.com", other)
        self.login("other@example.com", other)
        response = other.post("/profile", data={"action": "details", "name": "Other Shopper",
                                                "email": "new@example.com", "phone": "9876543211"})
        self.assertIn(b"already exists", response.data)
        self.assertEqual(self.row("SELECT email FROM users WHERE id = 2")[0], "other@example.com")


class CustomerReorderTest(ImprovementTest):
    def test_customer_can_reorder_owned_available_items(self):
        self.shopper()
        self.post("/cart/add/1", {"quantity": "1"})
        self.post("/checkout", {**ADDRESS, "expected_total": "249900"})
        response = self.post("/orders/1/reorder")
        self.assertIn(b"Added 1 available item", response.data)
        self.assertEqual(self.row("SELECT quantity FROM cart_items")[0], 1)

    def test_customer_cannot_reorder_another_customers_order(self):
        self.shopper()
        self.post("/cart/add/1", {"quantity": "1"})
        self.post("/checkout", {**ADDRESS, "expected_total": "249900"})
        other = self.app.test_client()
        self.register("ravi@example.com", other)
        self.login("ravi@example.com", other)
        self.assertEqual(other.post("/orders/1/reorder").status_code, 404)


class OrderStatusTest(ImprovementTest):
    def test_stale_and_skipped_changes_are_rejected(self):
        self.shopper()
        self.post("/cart/add/1", {"quantity": "1"})
        self.post("/checkout", {**ADDRESS, "expected_total": "249900"})
        admin = self.admin()
        url = "/admin/orders/1/status"
        self.assertIn(b"allows Confirmed or Cancelled",
                      self.post(url, {"status": "Delivered", "current_status": "Pending"}, admin).data)
        self.post(url, {"status": "Confirmed", "current_status": "Pending"}, admin)
        self.assertIn(b"already Confirmed",
                      self.post(url, {"status": "Cancelled", "current_status": "Pending"}, admin).data)
        self.assertEqual(self.row("SELECT status FROM orders")[0], "Confirmed")

class AdminFeedbackTest(ImprovementTest):
    def test_messages_name_what_changed(self):
        admin = self.admin()
        self.assertIn(b"Smart Watch now has 7", self.post("/admin/products/2/stock", {"stock": "7"}, admin).data)
        self.assertIn(b"Smart Watch is now inactive", self.post("/admin/products/2/toggle", client=admin).data)
        self.assertIn(b"Smart Watch was deleted", self.post("/admin/products/2/delete", client=admin).data)

class MissingRecordTest(ImprovementTest):
    def test_huge_and_missing_ids_show_a_404_page(self):
        huge = "9" * 20
        self.assertEqual(self.client.get(f"/products/{huge}").status_code, 404)
        self.shopper()
        self.assertEqual(self.client.get(f"/orders/{huge}").status_code, 404)
        page = self.post("/products/999/reviews", {"rating": "5", "review_text": "x" * 20})
        self.assertEqual(page.status_code, 404)
        self.assertIn(b"Back to home", page.data)
        admin = self.admin()
        for path in (f"/admin/orders/{huge}", "/admin/products/999/edit"):
            response = admin.get(path)
            self.assertEqual(response.status_code, 404, path)
            self.assertIn(b"Back to dashboard", response.data)

class ResponsiveMarkupTest(ImprovementTest):
    def test_admin_product_cells_are_labelled_for_small_screens(self):
        page = self.admin().get("/admin/products").data
        self.assertIn(b"stack-table", page)
        self.assertIn(b'data-label="Actions"', page)

class AccessibilityTest(ImprovementTest):
    def test_skip_link_current_page_and_sort_button(self):
        page = self.client.get("/products").data
        self.assertIn(b'href="#main-content"', page)
        self.assertNotIn(b"this.form.submit()", page)
        self.assertIn(b'type="submit">Sort</button>', page)
        self.assertIn(b'aria-current="page"', self.admin().get("/admin/orders").data)


if __name__ == "__main__":
    unittest.main()
