"""Tests for the recently viewed product history."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app import create_app


class RecentlyViewedTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.app = create_app({
            "TESTING": True,
            "DATABASE": os.path.join(self.folder.name, "recent.db"),
            "ADMIN_EMAIL": "admin@shopease.com",
            "ADMIN_PASSWORD": "Admin@123",
        })
        self.client = self.app.test_client()

    def tearDown(self):
        self.folder.cleanup()

    def test_history_tracks_latest_six_without_duplicates(self):
        for product_id in (1, 2, 3, 1, 4, 5, 6, 7):
            self.assertEqual(self.client.get(f"/products/{product_id}").status_code, 200)
        page = self.client.get("/recently-viewed")
        self.assertIn(b"Recently viewed products", page.data)
        with self.client.session_transaction() as session:
            self.assertEqual(session["recently_viewed_product_ids"], [7, 6, 5, 4, 1, 3])
        self.assertNotIn(b"Smart Watch", page.data)

    def test_history_ignores_inactive_products_and_clear_removes_it(self):
        self.client.get("/products/1")
        with self.app.app_context():
            from database.db import execute
            execute("UPDATE products SET is_active = 0 WHERE id = 1")
        page = self.client.get("/recently-viewed")
        self.assertIn(b"No recently viewed products", page.data)
        with self.client.session_transaction() as session:
            self.assertEqual(session["recently_viewed_product_ids"], [])

        self.client.get("/products/2")
        self.client.get("/login")
        with self.client.session_transaction() as session:
            token = session["_csrf"]
        cleared = self.client.post("/recently-viewed/clear", data={"csrf_token": token}, follow_redirects=True)
        self.assertIn(b"No recently viewed products", cleared.data)
        with self.client.session_transaction() as session:
            self.assertNotIn("recently_viewed_product_ids", session)

    def test_history_is_session_private(self):
        self.client.get("/products/1")
        another = self.app.test_client()
        page = another.get("/recently-viewed")
        self.assertIn(b"No recently viewed products", page.data)


if __name__ == "__main__":
    unittest.main()
