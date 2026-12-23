# ShopEase - Customer Workflow Review

**Reviewer:** Ashwini (Improvement & Optimization Developer)
**Baseline:** `main` at commit 6b37ca9
**Method:** scripted requests against a temporary database with Flask's test client, plus code reading.

## Journey covered

Register, login, browse products, product details, cart, checkout, order history.

## Reproducible issues found before making changes

| No. | Steps | Actual result | Expected | Task |
|---|---|---|---|---|
| 1 | POST a cart update for a product that is not in the cart | "Cart updated." is shown | Say the item is not in the cart | 3 |
| 2 | POST a cart update for an out-of-stock product | "Quantity must be between 1 and 0." | Say the product is unavailable | 3 |
| 3 | Add a product to the cart, then deactivate it as admin, open the cart | Its price is still in the total | Leave it out of the total | 5 |
| 4 | Open `/products/99999999999999999999` | HTTP 500 (OverflowError) | HTTP 404 | 16 |
| 5 | Enter `1e3` or `1_000` as a product price (admin form validator) | Accepted as 1000 | Rejected | 12 |

## Other observations (not in my assigned tasks)

- The compare page shows the original price for discounted products.
- "Price: Low to High" sorts by the original price, not the discounted price.
