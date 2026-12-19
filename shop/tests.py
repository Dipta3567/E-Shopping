"""
Tests for the E-Shopping web app.   Run:  python manage.py test

Django makes a separate empty test database (test_e_shop), runs every test in it,
and deletes it at the end, so your real data is never touched.

Part 1 replays test_data/original-python-outputs.json: what the ORIGINAL Python
classes (users.py, shop.py, product.py, ProductItem.py, Orders.py) did in 13
scenarios, recorded step by step. The Django app must end in the same state after
every step, except on the steps where the Python was wrong (FIXED below says what
changes and why). Part 2 checks the rules and fixes one by one. Part 3 opens the
pages like a browser would.
"""

import copy
import json
from io import StringIO
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse

from . import services
from .forms import AddToCartForm, PersonForm, ProductForm
from .models import MAX_PRICE, MAX_STOCK, CartItem, Customer, Order, OrderItem, Product, Seller, tk

User = get_user_model()
PY = json.loads((Path(__file__).parent / "test_data" / "original-python-outputs.json").read_text())
PASSWORD = "Practice-pass-42"
PRODUCTS = [("Iphone", 100000, 10, 0), ("Samsung", 80000, 20, 0), ("Macbook", 70000, 30, 1), ("PC", 50000, 40, 1)]


def make_seller(i=1):
    return services.open_seller(f"Seller {i}", f"s{i}@test.example", "01700000000", "Test road", PASSWORD)


def make_customer(i=1):
    return services.open_customer(f"Customer {i}", f"c{i}@test.example", "01800000000", "Test road", PASSWORD)


# ----- Part 1: replaying the original program ---------------------------------------

def python_outcome(step):
    """What the Python printed, in one word (None for 'view' steps)."""
    out = step["output"]
    if step["step"].startswith(("view", "customer views", "seller 1 views", "seller 2 views")):
        return None
    for text, word in (("Item Added!!", "added"), ("Item Added", "listed"), ("Item Quantity exceeded", "too_many"),
                       ("Item Not Found", "not_found"), ("Product not found", "not_found"),
                       ("Item Deleted", "deleted"), ("There are no products", "nothing_to_delete"),
                       ("paid successfully", "paid")):
        if text in out:
            return word
    return "?"


def django_outcome(kind, result):
    if result is None:
        return None
    if result.ok:
        return {"add": "added", "new": "listed", "delete": "deleted", "pay": "paid"}[kind]
    msg = result.message
    if "left" in msg or "sold out" in msg:
        return "too_many"
    if "not found" in msg.lower():
        return "not_found"
    if msg.startswith("There are no products"):
        return "nothing_to_delete"
    return "refused"


def python_snap(step):
    return {
        "shelf": step["shelf"],
        "seller1": step["sellers"][0]["products"], "seller2": step["sellers"][1]["products"],
        "earn": [s["earn"] for s in step["sellers"]],
        "cart": step["cart"], "total": step["total"], "outcome": python_outcome(step),
    }


def snap(sellers, customer, outcome):
    rows = lambda qs: [[p.name, p.price, p.quantity] for p in qs]  # noqa: E731
    for s in sellers:
        s.refresh_from_db()
    cart = list(customer.cart())
    return {
        "shelf": rows(Product.objects.filter(is_listed=True).order_by("id")),
        "seller1": rows(sellers[0].product_list()), "seller2": rows(sellers[1].product_list()),
        "earn": [s.earned for s in sellers],
        "cart": [[r.product.name, r.product.price, r.quantity] for r in cart],
        "total": customer.cart_total(), "outcome": outcome,
    }


def change(**values):
    """A fix: set these keys in the expected snapshot."""
    def apply(expected, previous):
        expected.update(copy.deepcopy(values))
        return expected
    return apply


def refused(expected, previous):
    """A fix where the app refuses the step, so nothing changes."""
    return dict(copy.deepcopy(previous), outcome="refused")


def unchanged_view(expected, previous):
    """A 'view' step right after a fixed step: same state as before it."""
    return dict(copy.deepcopy(previous), outcome=None)


NOT_PAID_YET = [0, 0]   # Python paid sellers when the item went in the cart; here only when the bill is paid

# Steps where the app is meant to differ, because the Python had a bug there.
# scenario -> {step number: what changes}
FIXED = {
    "buy_and_pay": {i: change(earn=NOT_PAID_YET) for i in range(4)},
    "too_many": {i: change(earn=NOT_PAID_YET) for i in (1, 2, 3)},
    # Python put -5 Macbooks in the cart, 5 back on the shelf, and took 3,50,000 Tk from the seller.
    "negative_quantity": {0: refused, 1: unchanged_view},
    # Python put "0 x Macbook" in the cart.
    "zero_quantity": {0: refused},
    # Python removed the FIRST "iphone" on the shelf (seller 1's!) when seller 2 deleted its own,
    # then paid seller 1 for seller 2's deleted phone.
    "delete_same_name": {
        1: change(shelf=[["Iphone", 100000, 10], ["Samsung", 80000, 20], ["Macbook", 70000, 30], ["PC", 50000, 40]]),
        2: change(shelf=[["Iphone", 100000, 9], ["Samsung", 80000, 20], ["Macbook", 70000, 30], ["PC", 50000, 40]],
                  seller1=[["Iphone", 100000, 9], ["Samsung", 80000, 20]], earn=NOT_PAID_YET,
                  cart=[["Iphone", 100000, 1]], total=100000),
    },
    "earn_before_paying": {0: change(earn=NOT_PAID_YET), 1: change(earn=NOT_PAID_YET)},
    # Python left a deleted product in the cart, and the customer could still pay for it.
    "deleted_product_in_cart": {0: change(earn=NOT_PAID_YET), 1: change(earn=NOT_PAID_YET, cart=[], total=0),
                                2: unchanged_view, 3: refused},
    "all_sold_out": {1: change(earn=NOT_PAID_YET), 2: change(earn=NOT_PAID_YET)},
    "empty_list_hides_earnings": {0: change(earn=NOT_PAID_YET)},
    # Python "paid" an empty cart: "Total Bill 0 paid successfully".
    "empty_cart": {1: change(outcome="refused")},
}


class ReplayOriginalPython(TestCase):
    """Part 1: the same steps as the recording, compared step by step."""

    def setUp(self):
        self.sellers = [make_seller(1), make_seller(2)]
        self.customer = make_customer(1)

    def add_products(self):
        for name, price, qty, who in PRODUCTS:
            assert self.sellers[who].add_product(name, price, qty).ok

    # Small helpers so the step lists read like the recording: (kind, action)
    def add(self, name, qty):
        return "add", lambda: self.customer.add_to_cart_by_name(name, qty)

    def new(self, who, name, price, qty):
        return "new", lambda: self.sellers[who].add_product(name, price, qty)

    def delete(self, who, name):
        return "delete", lambda: self.sellers[who].delete_product(name)

    def pay(self):
        return "pay", lambda: self.customer.pay_bill()[0]

    def view(self):
        return "view", lambda: None

    def run_scenario(self, name, steps, with_products=True):
        if with_products:
            self.add_products()
        recorded = PY[name]
        self.assertEqual(len(recorded), len(steps), f"{name}: step count")
        previous = snap(self.sellers, self.customer, None)   # the state before the first step
        for i, (step, (kind, action)) in enumerate(zip(recorded, steps)):
            with self.subTest(scenario=name, step=i, what=step["step"]):
                got = snap(self.sellers, self.customer, django_outcome(kind, action()))
                expected = python_snap(step)
                fix = FIXED.get(name, {}).get(i)
                if fix:
                    expected = fix(expected, previous)
                self.assertEqual(got, expected)
                previous = got

    def test_every_recorded_scenario_is_replayed(self):
        names = {n[len("test_"):] for n in dir(self) if n.startswith("test_") and n[5:] in PY}
        self.assertEqual(names, {k for k in PY if not k.startswith("_")})

    def test_shop_setup(self):
        self.run_scenario("shop_setup", [self.new(w, n, p, q) for n, p, q, w in PRODUCTS] + [self.view(), self.view()],
                          with_products=False)

    def test_buy_and_pay(self):
        self.run_scenario("buy_and_pay", [self.add("Iphone", 2), self.add("samsung", 1), self.add("IPHONE", 1),
                                          self.view(), self.pay(), self.view(), self.view()])

    def test_too_many(self):
        self.run_scenario("too_many", [self.add("PC", 41), self.add("PC", 40), self.view(), self.add("PC", 1)])

    def test_not_found(self):
        self.run_scenario("not_found", [self.add("Nokia", 1)])

    def test_empty_cart(self):
        self.run_scenario("empty_cart", [self.view(), self.pay()])

    def test_negative_quantity(self):
        self.run_scenario("negative_quantity", [self.add("Macbook", -5), self.view()])

    def test_zero_quantity(self):
        self.run_scenario("zero_quantity", [self.add("Macbook", 0)])

    def test_seller_delete(self):
        self.run_scenario("seller_delete", [self.delete(0, "samsung"), self.delete(0, "Nokia"),
                                            self.delete(0, "PC"), self.view()])

    def test_delete_same_name(self):
        self.run_scenario("delete_same_name", [self.new(1, "Iphone", 90000, 5), self.delete(1, "iphone"),
                                               self.add("iphone", 1)])

    def test_earn_before_paying(self):
        self.run_scenario("earn_before_paying", [self.add("Macbook", 2), self.view()])

    def test_deleted_product_in_cart(self):
        self.run_scenario("deleted_product_in_cart", [self.add("Macbook", 2), self.delete(1, "Macbook"),
                                                      self.view(), self.pay()])

    def test_all_sold_out(self):
        self.run_scenario("all_sold_out", [self.new(0, "Charger", 500, 1), self.add("Charger", 1), self.view()],
                          with_products=False)

    def test_empty_list_hides_earnings(self):
        self.run_scenario("empty_list_hides_earnings", [self.add("Iphone", 1), self.pay(), self.delete(0, "Iphone"),
                                                        self.delete(0, "Samsung"), self.view()])

    def test_fixed_steps_really_differ_from_python(self):
        """Every FIXED step must change something; otherwise it isn't a fix and should go."""
        for name, fixes in FIXED.items():
            for i, fix in fixes.items():
                if fix in (refused, unchanged_view):
                    continue
                expected = python_snap(PY[name][i])
                with self.subTest(scenario=name, step=i):
                    self.assertNotEqual(fix(copy.deepcopy(expected), None), python_snap(PY[name][i]))


# ----- Part 2: rules and fixes ------------------------------------------------------

class RulesAndFixes(TestCase):
    def setUp(self):
        self.seller = make_seller(1)
        self.customer = make_customer(1)
        self.seller.add_product("Iphone", 100000, 10)
        self.iphone = self.seller.find_own("iphone")

    def test_tk_format(self):
        self.assertEqual(tk(0), "0 Tk")
        self.assertEqual(tk(380000), "3,80,000 Tk")
        self.assertEqual(tk(12345678), "1,23,45,678 Tk")

    def test_duplicate_email_is_refused(self):
        """Python let the same email sign up twice (the recording shows both were created)."""
        self.assertEqual(PY["_accounts"]["duplicate_email_both_created"], [True, True])
        form = PersonForm({"name": "X", "email": "S1@Test.Example", "phone": "01700000000", "address": "a",
                           "password1": PASSWORD, "password2": PASSWORD})
        self.assertFalse(form.is_valid())
        self.assertIn("already has an account", form.errors["email"][0])

    def test_sign_in_ignores_email_capitals_and_keeps_roles_apart(self):
        self.assertFalse(PY["_accounts"]["email_with_capitals_logs_in"])
        person, _ = services.sign_in("customer", "c1@test.example", PASSWORD)
        self.assertEqual(person, self.customer)
        person, error = services.sign_in("customer", "s1@test.example", PASSWORD)   # a seller, not a customer
        self.assertIsNone(person)
        self.assertIn("Wrong email or password", error)

    def test_passwords_are_hashed(self):
        user = User.objects.get(username="c1@test.example")
        self.assertNotIn(PASSWORD, user.password)
        self.assertTrue(user.password.startswith("pbkdf2_sha256$"))

    def test_password_rules(self):
        form = PersonForm({"name": "X", "email": "new@test.example", "phone": "01700000000", "address": "a",
                           "password1": "", "password2": ""})
        self.assertFalse(form.is_valid())   # Python took an empty password
        form = PersonForm({"name": "X", "email": "new@test.example", "phone": "01700000000", "address": "a",
                           "password1": PASSWORD, "password2": PASSWORD + "x"})
        self.assertIn("different", form.errors["password2"][0])

    def test_product_rules(self):
        self.assertFalse(self.seller.add_product("Iphone", 0, 5).ok)
        self.assertFalse(self.seller.add_product("Iphone", -100, 5).ok)
        self.assertFalse(self.seller.add_product("Phone", 100, 0).ok)
        self.assertFalse(self.seller.add_product("Phone", MAX_PRICE + 1, 1).ok)
        self.assertFalse(self.seller.add_product("Phone", 100, MAX_STOCK + 1).ok)
        self.assertFalse(self.seller.add_product("   ", 100, 1).ok)
        result = self.seller.add_product("  IPHONE ", 90000, 1)   # same name, same seller
        self.assertFalse(result.ok)
        self.assertIn("already sell", result.message)
        other = make_seller(2)
        self.assertTrue(other.add_product("Iphone", 90000, 1).ok)   # another seller may
        self.assertTrue(self.seller.add_product("Galaxy   S24", 90000, 1).ok)
        self.assertTrue(Product.objects.filter(name="Galaxy S24").exists())

    def test_product_form_takes_commas_and_refuses_letters(self):
        form = ProductForm({"name": "PC", "price": "50,000", "quantity": " 40 "})
        self.assertTrue(form.is_valid())
        self.assertEqual((form.cleaned_data["price"], form.cleaned_data["quantity"]), (50000, 40))
        for bad in ("abc", "1.5", "-3", "", "0"):
            with self.subTest(bad=bad):
                self.assertFalse(AddToCartForm({"quantity": bad}).is_valid())

    def test_remove_from_cart_puts_items_back(self):
        self.assertTrue(self.customer.add_to_cart(self.iphone, 3).ok)
        self.iphone.refresh_from_db()
        self.assertEqual(self.iphone.quantity, 7)
        self.assertTrue(self.customer.remove_from_cart(self.iphone).ok)
        self.iphone.refresh_from_db()
        self.assertEqual(self.iphone.quantity, 10)
        self.assertFalse(self.customer.cart_items.exists())
        self.assertFalse(self.customer.remove_from_cart(self.iphone).ok)

    def test_paying_saves_an_order_and_pays_each_seller_their_part(self):
        other = make_seller(2)
        other.add_product("PC", 50000, 5)
        self.customer.add_to_cart(self.iphone, 2)
        self.customer.add_to_cart(other.find_own("PC"), 1)
        result, order = self.customer.pay_bill(250000)
        self.assertTrue(result.ok)
        self.assertIn("2,50,000 Tk", result.message)
        self.assertEqual(order.total, 250000)
        self.assertEqual(order.number, f"ORD-{order.pk:06d}")
        self.assertEqual([(i.product_name, i.quantity, i.line_total) for i in order.items.order_by("id")],
                         [("Iphone", 2, 200000), ("PC", 1, 50000)])
        self.seller.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual((self.seller.earned, other.earned), (200000, 50000))
        self.assertEqual(self.customer.cart_count(), 0)
        self.assertEqual(self.seller.sales().count(), 1)

    def test_a_changed_price_stops_the_payment(self):
        self.customer.add_to_cart(self.iphone, 1)
        self.seller.update_product(self.iphone, 120000, 9)
        result, order = self.customer.pay_bill(100000)
        self.assertFalse(result.ok)
        self.assertIsNone(order)
        self.assertIn("1,20,000 Tk", result.message)
        self.assertEqual(Order.objects.count(), 0)

    def test_old_orders_keep_their_copy_after_delete_and_price_change(self):
        self.customer.add_to_cart(self.iphone, 1)
        _, order = self.customer.pay_bill()
        self.seller.update_product(self.iphone, 5, 1)
        self.seller.delete_product(self.iphone)
        item = OrderItem.objects.get(order=order)
        self.assertEqual((item.product_name, item.price), ("Iphone", 100000))

    def test_update_product(self):
        self.assertTrue(self.seller.update_product(self.iphone, 95000, 0).ok)
        self.iphone.refresh_from_db()
        self.assertEqual((self.iphone.price, self.iphone.quantity), (95000, 0))
        self.assertFalse(Product.objects.on_shelf().exists())   # sold out: hidden from customers
        self.assertEqual(self.seller.product_list().count(), 1)  # but still in the seller's list
        self.assertFalse(self.seller.update_product(self.iphone, 0, 1).ok)
        other = make_seller(2)
        self.assertFalse(other.update_product(self.iphone, 1, 1).ok)   # not theirs

    def test_seller_cannot_delete_another_sellers_product(self):
        other = make_seller(2)
        other.add_product("PC", 50000, 5)
        self.assertFalse(self.seller.delete_product(other.find_own("PC")).ok)
        self.assertTrue(other.find_own("PC").is_listed)

    def test_add_by_name_when_two_sellers_sell_it(self):
        other = make_seller(2)
        other.add_product("iphone", 90000, 2)
        result = self.customer.add_to_cart_by_name("IPhone", 1)
        self.assertFalse(result.ok)
        self.assertIn("2 sellers sell", result.message)
        self.assertTrue(self.customer.add_to_cart(other.find_own("iphone"), 1).ok)

    def test_quantity_must_be_a_whole_number_from_1(self):
        for bad in (0, -5, 1.5, True, "3"):
            with self.subTest(bad=bad):
                self.assertFalse(self.customer.add_to_cart(self.iphone, bad).ok)
        self.iphone.refresh_from_db()
        self.assertEqual(self.iphone.quantity, 10)


# ----- Part 3: the pages -----------------------------------------------------------

class Pages(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()
        self.seller = make_seller(1)
        self.seller.add_product("Iphone", 100000, 10)
        self.customer = make_customer(1)

    def sign_in(self, role, email):
        r = self.client.post(reverse(f"shop:{role}"), {"action": "signin", "email": email, "password": PASSWORD})
        self.assertRedirects(r, reverse(f"shop:{role}_dashboard"))

    def test_home(self):
        r = self.client.get(reverse("shop:home"))
        self.assertContains(r, "Seller panel")
        self.assertContains(r, "Customer panel")

    def test_customer_signup_shop_and_pay(self):
        r = self.client.post(reverse("shop:customer"), {
            "action": "signup", "name": "New Person", "email": "New@Test.Example", "phone": "01711111111",
            "address": "Agrabad", "password1": PASSWORD, "password2": PASSWORD}, follow=True)
        self.assertContains(r, "Account successfully created")
        self.assertContains(r, "Iphone")
        iphone = Product.objects.get(name="Iphone")
        r = self.client.post(reverse("shop:cart_add", args=[iphone.pk]), {"quantity": "2"}, follow=True)
        self.assertContains(r, "Added 2 Iphone to your cart.")
        r = self.client.post(reverse("shop:cart_add", args=[iphone.pk]), {"quantity": "abc"}, follow=True)
        self.assertContains(r, "Enter the quantity as a number.")
        r = self.client.get(reverse("shop:customer_dashboard") + "?tab=cart")
        self.assertContains(r, "2,00,000 Tk")
        r = self.client.get(reverse("shop:customer_pay"))
        self.assertContains(r, "Total bill")
        r = self.client.post(reverse("shop:customer_pay"), {"expected_total": "200000"}, follow=True)
        self.assertContains(r, "Total bill 2,00,000 Tk paid successfully.")
        self.assertContains(r, "ORD-")
        r = self.client.get(reverse("shop:customer_pay"), follow=True)
        self.assertContains(r, "Your cart is empty.")

    def test_add_by_name_and_remove(self):
        self.sign_in("customer", "c1@test.example")
        r = self.client.post(reverse("shop:customer_dashboard"), {"action": "by_name", "name": "IPHONE",
                                                                  "quantity": "11"})
        self.assertContains(r, "Only 10 Iphone left. You asked for 11.")
        r = self.client.post(reverse("shop:customer_dashboard"), {"action": "by_name", "name": "Nokia",
                                                                  "quantity": "1"})
        self.assertContains(r, "Item not found.")
        self.client.post(reverse("shop:customer_dashboard"), {"action": "by_name", "name": "iphone", "quantity": "3"})
        iphone = Product.objects.get(name="Iphone")
        self.assertEqual(iphone.quantity, 7)
        r = self.client.post(reverse("shop:cart_remove", args=[iphone.pk]), follow=True)
        self.assertContains(r, "Took Iphone out of your cart.")
        iphone.refresh_from_db()
        self.assertEqual(iphone.quantity, 10)

    def test_search(self):
        self.seller.add_product("PC", 50000, 4)
        self.sign_in("customer", "c1@test.example")
        r = self.client.get(reverse("shop:customer_dashboard") + "?q=pc")
        self.assertContains(r, "PC")
        self.assertNotContains(r, "<h3>Iphone</h3>")

    def test_seller_pages(self):
        self.sign_in("seller", "s1@test.example")
        r = self.client.post(reverse("shop:seller_dashboard"), {"action": "add", "name": "PC", "price": "50,000",
                                                                "quantity": "40"}, follow=True)
        self.assertContains(r, "PC added to the shop.")
        r = self.client.post(reverse("shop:seller_dashboard"), {"action": "add", "name": "pc", "price": "1",
                                                                "quantity": "1"})
        self.assertContains(r, "You already sell pc.")
        pc = Product.objects.get(name="PC")
        r = self.client.post(reverse("shop:product_edit", args=[pc.pk]), {"price": "45000", "quantity": "0"},
                             follow=True)
        self.assertContains(r, "Sold out")
        self.assertContains(r, "45,000 Tk")
        r = self.client.get(reverse("shop:product_delete", args=[pc.pk]))
        self.assertContains(r, "Delete PC?")
        r = self.client.post(reverse("shop:product_delete", args=[pc.pk]), follow=True)
        self.assertContains(r, "PC deleted.")
        for tab in ("products", "add", "sales"):
            self.assertEqual(self.client.get(reverse("shop:seller_dashboard") + f"?tab={tab}").status_code, 200)

    def test_seller_sees_earnings_even_with_no_products(self):
        """Python printed "There are no product" and never showed Total Earned."""
        iphone = self.seller.find_own("Iphone")
        self.customer.add_to_cart(iphone, 1)
        self.customer.pay_bill()
        self.seller.delete_product(iphone)
        self.sign_in("seller", "s1@test.example")
        r = self.client.get(reverse("shop:seller_dashboard"))
        self.assertContains(r, "There are no products yet.")
        self.assertContains(r, "1,00,000 Tk")
        r = self.client.get(reverse("shop:seller_dashboard") + "?tab=sales")
        self.assertContains(r, "Customer 1")

    def test_seller_cannot_touch_another_sellers_product(self):
        other = make_seller(2)
        other.add_product("PC", 50000, 5)
        self.sign_in("seller", "s1@test.example")
        pc = other.find_own("PC")
        self.assertEqual(self.client.get(reverse("shop:product_edit", args=[pc.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("shop:product_delete", args=[pc.pk])).status_code, 404)

    def test_roles_are_kept_apart(self):
        self.sign_in("customer", "c1@test.example")
        r = self.client.get(reverse("shop:seller_dashboard"))
        self.assertRedirects(r, reverse("shop:seller"))
        self.client.post(reverse("shop:sign_out"))
        r = self.client.get(reverse("shop:customer_dashboard"))
        self.assertRedirects(r, reverse("shop:customer"))

    def test_sign_in_waits_after_three_wrong_tries(self):
        for _ in range(3):
            r = self.client.post(reverse("shop:customer"), {"action": "signin", "email": "c1@test.example",
                                                            "password": "wrong-password"})
        self.assertContains(r, "Too many wrong tries")
        r = self.client.post(reverse("shop:customer"), {"action": "signin", "email": "c1@test.example",
                                                        "password": PASSWORD})
        self.assertContains(r, "Too many wrong tries")

    def test_names_are_escaped(self):
        self.seller.add_product("<script>alert(1)</script>", 10, 1)
        self.sign_in("customer", "c1@test.example")
        r = self.client.get(reverse("shop:customer_dashboard"))
        self.assertNotContains(r, "<script>alert(1)</script>")
        self.assertContains(r, "&lt;script&gt;")

    def test_forms_need_the_csrf_token(self):
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.customer.user)
        iphone = self.seller.find_own("Iphone")
        self.assertEqual(strict.post(reverse("shop:cart_add", args=[iphone.pk]), {"quantity": "1"}).status_code, 403)

    def test_sign_out_and_cart_actions_need_post(self):
        self.sign_in("customer", "c1@test.example")
        self.assertEqual(self.client.get(reverse("shop:sign_out")).status_code, 405)
        iphone = self.seller.find_own("Iphone")
        self.assertEqual(self.client.get(reverse("shop:cart_add", args=[iphone.pk])).status_code, 405)


class SeedDemo(TestCase):
    def test_seed_reset_and_empty(self):
        call_command("seed_demo", stdout=StringIO())
        self.assertEqual(Seller.objects.count(), 2)
        self.assertEqual(Customer.objects.count(), 2)
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(CartItem.objects.count(), 2)
        self.assertEqual(Product.objects.filter(name="Samsung").count(), 2)
        self.assertTrue(services.sign_in("seller", "seller1@example.com", "demo1234")[0])
        call_command("seed_demo", "--reset", "--yes", stdout=StringIO())
        self.assertEqual(Order.objects.count(), 1)
        call_command("seed_demo", "--empty", "--yes", stdout=StringIO())
        self.assertEqual((Seller.objects.count(), Customer.objects.count(), Product.objects.count(),
                          User.objects.count()), (0, 0, 0, 0))


# ----- Regression tests for bugs found in review ------------------------------------

class Regressions(TestCase):
    def test_signup_double_submit_shows_a_message_not_a_crash(self):
        """Two sign-ups with the same email at once both pass the form's "email taken"
        check; the second hit the database's unique rule and crashed with a 500."""
        from unittest import mock

        make_customer(1)
        cache.clear()
        with mock.patch("shop.forms.PersonForm.clean_email", lambda form: form.cleaned_data["email"].lower()):
            r = self.client.post(reverse("shop:customer"), {
                "action": "signup", "name": "Twin", "email": "c1@test.example", "phone": "01711111111",
                "address": "Agrabad", "password1": PASSWORD, "password2": PASSWORD})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "already has an account")
        self.assertEqual(Customer.objects.count(), 1)

    def test_seed_demo_reset_without_a_keyboard_does_not_crash(self):
        """--reset without --yes called input(); with no terminal (a script, CI) that
        raised EOFError and printed a traceback."""
        from unittest import mock

        from django.core.management.base import CommandError
        with mock.patch("builtins.input", side_effect=EOFError):
            with self.assertRaisesMessage(CommandError, "Nothing was deleted"):
                call_command("seed_demo", "--reset", stdout=StringIO())
