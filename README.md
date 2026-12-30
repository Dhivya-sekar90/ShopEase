# ShopEase – E-Commerce Management System

Initial project by **Dhivya**: the foundation and core customer and admin features.

**Stack:** Python Flask, SQLite, HTML, CSS, JavaScript, Bootstrap 5 (bundled locally, so the site works offline).

## Run on Windows 11 (PowerShell)

Requires Python 3.10 or newer (`py --version`). Open the `ShopEase` folder in VS Code, open a terminal (``Ctrl+` ``) and run:

```powershell
py -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe app.py
```

Open <http://127.0.0.1:5000>. Press `Ctrl+C` to stop. These commands do not need the virtual environment to be activated, so the PowerShell execution policy does not get in the way.

The database `database/shopease.db` is created on first run with sample categories and products.

## Default admin login

| | |
|---|---|
| URL | <http://127.0.0.1:5000/admin/login> |
| Email | `admin@shopease.com` |
| Password | `Admin@123` |

This password is public in this repository and is for local development only. Before any real deployment, set your own **before the first run** (or delete the database so it is recreated):

```powershell
$env:SHOPEASE_ADMIN_EMAIL = "you@example.com"
$env:SHOPEASE_ADMIN_PASSWORD = "a-long-unique-password"
```

Customers create their own accounts at `/register`.

## Run the tests

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests -v
```

Tests use a temporary database and do not touch your data.

The manual regression steps and known limitations are in [docs/regression-tests.md](docs/regression-tests.md).

## Reset the data

Stop the app, then:

```powershell
Remove-Item .\database\shopease.db
```

## Features

**Customer:** register, login, logout, profile and password change, homepage, product list, categories, search, product details, cart, wishlist (including move-to-cart), product comparison, recently viewed products, checkout with delivery address and coupon discounts, Cash on Delivery, order confirmation, history, tracking and downloadable order invoices. Customers can submit product questions and, after a verified delivered purchase, create or edit product reviews and ratings. Order status changes and question answers appear in customer notifications.

**Admin:** separate login, dashboard (products, customers, orders, sales), add / edit / deactivate / delete products, stock management, coupon creation and management, all orders, status updates, product question answers, sales information and downloadable sales CSV exports.

## Behaviour notes

- Order status moves `Pending → Confirmed → Shipped → Out for Delivery → Delivered`. An order can be cancelled before delivery, which returns its stock. Payment becomes `Paid` on delivery.
- "Delivered sales" counts only delivered orders.
- Coupon discounts are applied and validated on the server during checkout; the final order and payment totals include the discount.
- Product reviews require a delivered purchase of that product. A customer can update their own review rather than creating duplicate reviews.
- Product comparison and recently viewed history are maintained per browser session. Comparison is limited to four products.
- Customers can download invoices only for their own orders. Admin sales CSV exports exclude cancelled orders and protect spreadsheet cells against formula injection.
- A product that appears in any order is deactivated instead of deleted, so order history stays intact.
- A cart line holds at most 10 units.
- To add a product picture, copy a `.png`, `.jpg`, `.webp` or `.svg` file into `static/images/`, then select it in the product form.
- One browser holds one login at a time. To use customer and admin together, use a private window for one of them.

## Security

Hashed passwords, signed session cookies, CSRF tokens on every POST form, parameterised SQL, role checks on all admin routes, owner checks on customer orders, server-side validation and no collection of card details.

The built-in Flask server is for development. A public deployment needs a production server, HTTPS and `SESSION_COOKIE_SECURE`; login rate limiting is not included.

## Project structure

```
ShopEase/
├── app.py              # application factory and entry point
├── config.py           # settings
├── database/           # schema.sql, connection helpers, seed data
├── routes/             # one Flask blueprint per feature area
│   ├── auth.py  shop.py  cart.py  wishlist.py  orders.py  admin.py
├── templates/          # Jinja pages (shop, auth, account, admin)
├── static/             # css, js, images, vendor (Bootstrap)
├── utils/              # security, validation, formatting helpers
└── tests/              # workflow tests
```

## Team collaboration

First push (create an empty repository on GitHub first):

```powershell
git init
git add .
git commit -m "Initial ShopEase project"
git branch -M main
git remote add origin https://github.com/<your-username>/ShopEase.git
git push -u origin main
```

Each teammate then works on a branch and opens a pull request:

```powershell
git checkout -b feature/short-name
# make changes, run the tests
git add .
git commit -m "Describe the change"
git push -u origin feature/short-name
```

To add a feature area, create `routes/<name>.py` with a blueprint, register it in `routes/__init__.py` and put its pages under `templates/`.

`schema.sql` only creates missing tables. If you change an existing table, teammates must delete their local database (see above) or you must provide a migration script.