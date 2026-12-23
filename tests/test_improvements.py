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


if __name__ == "__main__":
    unittest.main()
