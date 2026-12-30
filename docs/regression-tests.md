# Regression tests

## Automated

    .\venv\Scripts\python.exe -m unittest discover -s tests -v

`tests/test_improvements.py` covers cart limits, unavailable products, server totals,
checkout validation, duplicate orders, order ownership, admin forms and status changes,
missing records and basic accessibility. Tests use a temporary database.

## Manual (in a browser)

| Area | Steps | Expected |
|---|---|---|
| Cart | Add a product, change quantity above stock | Rejected with a message |
| Clear cart | Press "Clear cart" | Confirmation dialog, then empty state |
| Checkout | Submit with City = `12345` | Message beside City |
| Duplicate order | Double-click "Place order", then use Back and resubmit | One order only |
| Admin status | Choose "Cancelled" and update | Confirmation dialog |
| Mobile (375px) | Open Admin > Products | Each product is a card; all buttons visible |
| Keyboard | Press Tab on any page | "Skip to main content", visible focus outline |

## Known limitations

- The compare page and price sorting use the price before discount.
- No login rate limiting.
- The footer link removal (task 19) is waiting for owner approval.
