# E-Shopping

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white) ![Django](https://img.shields.io/badge/Django-5.2-092E20?logo=django&logoColor=white) ![MySQL](https://img.shields.io/badge/MySQL-8-4479A1?logo=mysql&logoColor=white) ![SQLite](https://img.shields.io/badge/SQLite-supported-003B57?logo=sqlite&logoColor=white) ![Tests](https://img.shields.io/badge/tests-45%20passing-brightgreen) ![License](https://img.shields.io/badge/license-MIT-blue)

A multi-seller practice web shop built with Django: sellers list products, customers fill a cart and pay, and every paid bill is saved as an order.

E-Shopping started as a menu-driven Python console program and was rebuilt as a Django web application backed by MySQL (or SQLite for a quick local try). It is a learning project: there are no real products, no real payments, and it is not connected to any real store.

## Screenshots

> This app is not hosted online. You can run it on your own computer in a few minutes with the [Quick start](#quick-start-sqlite) below; the demo data used in these screenshots comes with it.

| Home page: choose the seller or customer panel | Customer: browse products and add them to the cart |
| --- | --- |
| <img src="docs/screenshots/home.png" alt="Home page: choose the seller or customer panel"> | <img src="docs/screenshots/customer-products.png" alt="Customer: browse products and add them to the cart"> |

| Customer: the cart and the bill | Customer: past orders |
| --- | --- |
| <img src="docs/screenshots/customer-cart.png" alt="Customer: the cart and the bill"> | <img src="docs/screenshots/customer-orders.png" alt="Customer: past orders"> |

| Seller: product list with stock | Seller: sales and earnings |
| --- | --- |
| <img src="docs/screenshots/seller-products.png" alt="Seller: product list with stock"> | <img src="docs/screenshots/seller-sales.png" alt="Seller: sales and earnings"> |

The shop name on every page is a setting (`SHOP_NAME` in `.env`, default `Bazaar`).

## Quick start (SQLite)

The fastest way to try the app, without installing MySQL. For the full MySQL setup, see [Getting started](#getting-started).

```bash
git clone https://github.com/Dipta3567/E-Shopping.git
cd E-Shopping
python -m venv venv
venv\Scripts\activate            # macOS / Linux: source venv/bin/activate
pip install -r requirements.txt
copy .env.example .env           # macOS / Linux: cp .env.example .env
```

Open `.env` and uncomment the line `DB_ENGINE=sqlite`. Then:

```bash
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Open <http://127.0.0.1:8000>. Sign in as a seller `seller1@example.com` or a customer `customer1@example.com`, password `demo1234`.

---

## Features

**Sellers**

- Sign up and sign in
- Add products with a name, price and stock quantity
- See all their products, with sold-out items marked
- Change a product's price or stock
- Delete a product (after a confirmation page); it is removed from every customer's cart
- See total earnings and a list of every sale (order, customer, item, quantity, amount)

**Customers**

- Sign up and sign in
- Browse every product in stock, with the seller's name
- Search products by name
- Add to the cart with an **Add** button, or by typing the product name (case-insensitive)
- View the cart and its total, and remove items
- Pay the bill from a confirmation page, and see past orders

**Business rules**

- Items placed in a cart are reserved: they are taken off the shelf immediately and put back if removed.
- A customer cannot add more than the available stock. Quantities must be whole numbers of 1 or more.
- Sellers are credited only when a bill is paid, each for their own items.
- Several sellers may sell a product with the same name; each seller can list a given name only once.
- If a price changes after the customer opens the confirmation page, the payment is stopped and the new total is shown.
- Paid orders keep their own copy of each item's name and price, so later price changes or deletions do not alter them.

**Security**

- CSRF protection on every form and automatic HTML escaping in templates
- Salted PBKDF2 password hashes and Django's password validators
- A 30-second wait after three wrong passwords for the same account
- Database transactions with row locks (`select_for_update`) so two customers cannot both buy the last item (row locks apply on MySQL; SQLite ignores them)

**Extras**

- A `seed_demo` management command that fills the shop with made-up demo data
- Django's built-in admin site at `/django-admin/` for inspecting the tables

## Tech stack

| Component | Technology |
| --- | --- |
| Language | Python 3.10 or newer |
| Web framework | Django 5.2 |
| Database | MySQL 8 (default) or SQLite (optional) |
| MySQL driver | PyMySQL (pure Python, no compiler needed) |
| Configuration | python-dotenv and a `.env` file |
| Front end | Django templates and plain CSS, no JavaScript |

## Getting started

### Prerequisites

- **Python 3.10+**. Check with `py --version` (Windows) or `python3 --version` (macOS/Linux).
- **MySQL 8.0+** for the default setup. MariaDB users need version 10.5 or newer; MariaDB has not been tested with this project. To try the app without MySQL, skip to [Quick start with SQLite](#quick-start-with-sqlite).

### 1. Clone the repository

```bash
git clone https://github.com/Dipta3567/E-Shopping.git
cd E-Shopping
```

### 2. Create a virtual environment and install dependencies

**Windows (PowerShell)**

```powershell
py -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

If PowerShell reports that running scripts is disabled, use Command Prompt and run `venv\Scripts\activate.bat` instead.

**macOS / Linux**

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 3. Create the MySQL database and user

Sign in to MySQL as an administrator (for example with the MySQL command-line client or MySQL Workbench) and run the following, replacing `choose-a-password` with a password of your choice:

```sql
CREATE DATABASE e_shop CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'e_shop_user'@'localhost' IDENTIFIED BY 'choose-a-password';
GRANT ALL PRIVILEGES ON e_shop.* TO 'e_shop_user'@'localhost';
GRANT ALL PRIVILEGES ON test_e_shop.* TO 'e_shop_user'@'localhost';
```

The last line allows Django's test runner to create and drop a temporary `test_e_shop` database. If you choose a different database name, update both grants (the test database is always `test_` plus the database name).

### 4. Configure the environment

Copy the example file:

```powershell
# Windows
copy .env.example .env
```

```bash
# macOS / Linux
cp .env.example .env
```

Then edit `.env`. At a minimum, set `DB_PASSWORD` to the password from step 3 and `DJANGO_SECRET_KEY` to a long random value, which you can generate with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(50))"
```

`.env` is listed in `.gitignore` and must never be committed.

### 5. Create the tables

```bash
python manage.py migrate
```

### 6. Load demo data (optional)

```bash
python manage.py seed_demo
```

This creates the following made-up accounts, plus products, one paid order and one waiting cart:

| Role | Email | Password |
| --- | --- | --- |
| Seller | `seller1@example.com`, `seller2@example.com` | `demo1234` |
| Customer | `customer1@example.com`, `customer2@example.com` | `demo1234` |

- `python manage.py seed_demo --reset` deletes all shop data and loads the demo again.
- `python manage.py seed_demo --empty` deletes all shop data and leaves the shop empty.

Both ask for confirmation; add `--yes` to skip the prompt. Django superusers are never deleted.

### Quick start with SQLite

To run the app without MySQL, set `DB_ENGINE=sqlite` in `.env` (the line is already in `.env.example`, commented out). Django then uses a local `db.sqlite3` file and the `DB_*` connection settings are ignored. Skip step 3 and continue with step 5.

## Configuration

All settings are read from `.env` in the project root, or from environment variables with the same names (environment variables take precedence).

| Variable | Default | Description |
| --- | --- | --- |
| `DJANGO_DEBUG` | `0` | Set to `1` for local development. Shows detailed error pages and lets `runserver` serve the CSS. |
| `DJANGO_SECRET_KEY` | none | Required when `DJANGO_DEBUG` is off. With debug on, an insecure development key is used if it is missing. |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma-separated host names the site may be served under. |
| `DB_ENGINE` | `mysql` | Set to `sqlite` to use a local `db.sqlite3` file instead of MySQL. |
| `DB_NAME` | `e_shop` | MySQL database name. |
| `DB_USER` | `e_shop_user` | MySQL user. |
| `DB_PASSWORD` | empty | MySQL password. |
| `DB_HOST` | `127.0.0.1` | MySQL host. |
| `DB_PORT` | `3306` | MySQL port. |
| `DJANGO_TIME_ZONE` | `Asia/Dhaka` | Time zone used to display dates. |
| `SHOP_NAME` | `Bazaar` | Shop name shown on every page. |

## Running the app

```bash
python manage.py runserver
```

Open <http://127.0.0.1:8000> in a browser and press `Ctrl+C` in the terminal to stop the server. To try a complete sale, use two browser sessions (for example a normal window and a private window): sign in as a seller in one and as a customer in the other.

To browse the tables in Django's admin site, create a superuser and open <http://127.0.0.1:8000/django-admin/>:

```bash
python manage.py createsuperuser
```

This setup is intended for local use. Deploying it publicly would additionally require `DJANGO_DEBUG=0`, HTTPS, a production web server and static file serving, which are not covered here.

## Running the tests

```bash
python manage.py test
```

Django creates a temporary test database, runs the suite and deletes the database afterwards, so existing data is not touched. The suite has 45 tests covering:

- **Behaviour compared with the original console program:** `shop/test_data/original-python-outputs.json` records the state of the original program's classes after every step of 13 scenarios. The tests replay each scenario against the web app and compare the results step by step. Steps where the original program had a bug are listed in `FIXED` in `shop/tests.py`, together with the expected corrected behaviour.
- **Business rules:** price, quantity and name validation, unique emails, password hashing and validation, cart removal, payment and seller earnings, price changes before payment, and order history.
- **Pages:** sign-up, sign-in, cart actions, payment, search, product management, access control between roles, the sign-in wait, CSRF enforcement and HTML escaping.
- **The `seed_demo` command**, including `--reset` and `--empty`.
- **Regression tests** for bugs fixed after review.

The full suite has been run on Windows 11 with Python 3.14 and SQLite. Running it against MySQL requires the `test_e_shop` grant from step 3.

## Project structure

```
e-shopping/
├── config/                     Django project package
│   ├── settings.py             Settings, read from .env
│   ├── urls.py                 Root URLs (shop app and /django-admin/)
│   ├── asgi.py
│   └── wsgi.py
├── shop/                       The shop application
│   ├── models.py               Tables and business rules (stock, cart, payment, earnings)
│   ├── services.py             Account creation and sign-in with the retry limit
│   ├── forms.py                Input parsing and validation
│   ├── views.py                One view per page
│   ├── urls.py                 Shop URLs
│   ├── admin.py                Django admin registration
│   ├── context_processors.py   Shop name and signed-in user for every template
│   ├── templatetags/           The `tk` currency filter
│   ├── templates/shop/         HTML templates (base.html is the shared layout)
│   ├── static/shop/styles.css  Stylesheet
│   ├── migrations/             Database migrations
│   ├── management/commands/    The seed_demo command
│   ├── test_data/              Recorded behaviour of the original console program
│   └── tests.py                Test suite
├── manage.py
├── requirements.txt
└── .env.example                Example configuration
```

### Data model

| Model | Table | Purpose |
| --- | --- | --- |
| `Seller` | `seller` | Seller profile and total earnings, linked one-to-one to a Django `User` |
| `Customer` | `customer` | Customer profile, linked one-to-one to a Django `User` |
| `Product` | `product` | A seller's product with price and stock still on the shelf |
| `CartItem` | `cart_item` | One row per product in a customer's cart |
| `Order` | `shop_order` | A paid bill |
| `OrderItem` | `order_item` | One line of a paid bill, with a copy of the product name and price |

Email addresses and password hashes are stored in Django's `auth_user` table. Each email address can belong to only one account (seller or customer); emails are case-insensitive.

## Design notes

- **Prices** are whole Taka, up to 10,00,000 Tk per item, displayed with Bangladeshi digit grouping. Stock is limited to 10,000 per product.
- **Cart prices** follow the current product price. The confirmation page records the total the customer saw, and payment is refused if it no longer matches.
- **Deleted products** are hidden rather than removed from the database, so past orders and sales still display correctly.
- **Payment** is simulated: confirming the bill creates the order and credits the sellers. There is no wallet or card processing.
- **Sessions** end when the browser closes or after 30 minutes of inactivity.
- **The sign-in retry limit** is stored in Django's in-memory cache, so it resets when the server restarts and is not shared between server processes.

## Troubleshooting

| Problem | Cause and fix |
| --- | --- |
| `Access denied for user 'e_shop_user'` | `DB_PASSWORD` in `.env` does not match the password from step 3, or step 3 was not run. |
| `Can't connect to MySQL server on '127.0.0.1'` | MySQL is not running. On Windows, start the **MySQL80** service from **Services**. On macOS with Homebrew, run `brew services start mysql`. On Linux, run `sudo systemctl start mysql` (the service may be called `mysqld`). |
| `Unknown database 'e_shop'` | Run the `CREATE DATABASE` statement from step 3. |
| `'cryptography' package is required` | Run `pip install -r requirements.txt` again inside the virtual environment. |
| `Set DJANGO_SECRET_KEY in your .env file` | `.env` is missing or has no `DJANGO_SECRET_KEY`, and debug mode is off. See step 4. |
| `No module named 'django'` | The virtual environment is not active. Activate it as shown in step 2. |
| Pages have no styling | `runserver` serves static files only when `DJANGO_DEBUG=1`. |
| `The shop already has accounts` when running `seed_demo` | Use `seed_demo --reset` to replace existing data with the demo. |

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.
