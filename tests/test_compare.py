"""Tests for the session-based product comparison workflow."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app import create_app


class ProductComparisonTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.app = create_app({
            "TESTING": True,
            "DATABASE": os.path.join(self.folder.name, "compare.db"),
            "ADMIN_EMAIL": "admin@shopease.com",
            "ADMIN_PASSWORD": "Admin@123",
        })
        self.client = self.app.test_client()

    def tearDown(self):
        self.folder.cleanup()

    def post(self, path):
        self.client.get("/login")
        with self.client.session_transaction() as session:
            token = session["_csrf"]
        return self.client.post(path, data={"csrf_token": token}, follow_redirects=True)

    def test_add_compare_remove_and_clear_products(self):
        page = self.post("/compare/add/1")
        self.assertIn(b"Product added to comparison", page.data)
        self.assertIn(b"Wireless Headphones", page.data)
        self.post("/compare/add/2")
        page = self.client.get("/compare")
        self.assertIn(b"Smart Watch", page.data)
        self.assertIn(b"Price", page.data)

        page = self.post("/compare/remove/1")
        self.assertNotIn(b"Wireless Headphones", page.data)
        self.assertIn(b"Smart Watch", page.data)

        page = self.post("/compare/clear")
        self.assertIn(b"No products selected", page.data)
        with self.client.session_transaction() as session:
            self.assertNotIn("compare_product_ids", session)

    def test_comparison_rejects_duplicates_unavailable_and_limits_four(self):
        self.post("/compare/add/1")
        duplicate = self.post("/compare/add/1")
        self.assertIn(b"already in your comparison list", duplicate.data)

        missing = self.post("/compare/add/999")
        self.assertIn(b"not available for comparison", missing.data)

        for product_id in (2, 3, 4):
            self.post(f"/compare/add/{product_id}")
        full = self.post("/compare/add/5")
        self.assertIn(b"up to 4 products", full.data)
        with self.client.session_transaction() as session:
            self.assertEqual(len(session["compare_product_ids"]), 4)

    def test_inactive_product_is_removed_when_comparison_page_loads(self):
        self.post("/compare/add/1")
        with self.app.app_context():
            from database.db import execute
            execute("UPDATE products SET is_active = 0 WHERE id = 1")
        page = self.client.get("/compare")
        self.assertIn(b"No products selected", page.data)
        with self.client.session_transaction() as session:
            self.assertEqual(session.get("compare_product_ids"), [])


if __name__ == "__main__":
    unittest.main()
