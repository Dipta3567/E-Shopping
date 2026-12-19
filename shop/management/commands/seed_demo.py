"""
python manage.py seed_demo            fill the shop with made-up demo sellers, customers and products
python manage.py seed_demo --reset    delete everything, then add the demo again
python manage.py seed_demo --empty    delete everything and leave it empty
Add --yes to skip the "are you sure?" question.

All names, emails, phone numbers and addresses here are made up. The first four
products are the ones the original test.py added (Iphone, Samsung, Macbook, PC,
with the same prices and quantities). Django superusers made with createsuperuser
are never deleted by this command.
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction as db_transaction

from shop import services
from shop.models import CartItem, Customer, Order, OrderItem, Product, Seller

User = get_user_model()

DEMO_PASSWORD = "demo1234"
DEMO_SELLERS = [
    {"name": "Karim Uddin", "phone": "01700000001", "address": "Agrabad, Chattogram",
     "products": [("Iphone", 100000, 10), ("Samsung", 80000, 20), ("Earbuds", 2500, 50), ("Phone cover", 350, 0)]},
    {"name": "Rina Begum", "phone": "01700000002", "address": "Khulshi, Chattogram",
     "products": [("Macbook", 70000, 30), ("PC", 50000, 40), ("Keyboard", 1800, 25), ("Samsung", 78000, 5)]},
]
DEMO_CUSTOMERS = [
    {"name": "Arif Hossain", "phone": "01800000001", "address": "GEC Circle, Chattogram"},
    {"name": "Farhana Akter", "phone": "01800000002", "address": "Chawkbazar, Chattogram"},
]


def seller_email(i):
    return f"seller{i}@example.com"


def customer_email(i):
    return f"customer{i}@example.com"


class Command(BaseCommand):
    help = "Fill the shop with made-up demo data (or wipe it with --reset / --empty)."

    def add_arguments(self, parser):
        group = parser.add_mutually_exclusive_group()
        group.add_argument("--reset", action="store_true", help="Delete everything, then add the demo.")
        group.add_argument("--empty", action="store_true", help="Delete everything and add nothing.")
        parser.add_argument("--yes", action="store_true", help="Don't ask before deleting.")

    def handle(self, *args, **opts):
        if opts["reset"] or opts["empty"]:
            if not opts["yes"]:
                try:
                    answer = input("This deletes every seller, customer, product, cart and order. Type yes to go on: ")
                except EOFError:   # no keyboard (a script or CI): don't guess, delete nothing
                    answer = ""
                if answer.strip().lower() != "yes":
                    raise CommandError("Nothing was deleted.")
            self.wipe()
            if opts["empty"]:
                self.stdout.write(self.style.SUCCESS("Everything is deleted. The shop is empty."))
                return
        elif Seller.objects.exists() or Customer.objects.exists():
            raise CommandError("The shop already has accounts. Use --reset to delete them and add the demo.")
        self.fill()
        self.stdout.write(self.style.SUCCESS(
            f"Demo added. Sign in as {seller_email(1)} (seller) or {customer_email(1)} (customer), "
            f"password {DEMO_PASSWORD}."))

    @db_transaction.atomic
    def wipe(self):
        OrderItem.objects.all().delete()
        Order.objects.all().delete()
        CartItem.objects.all().delete()
        Product.objects.all().delete()
        user_ids = list(Seller.objects.values_list("user_id", flat=True)) + \
            list(Customer.objects.values_list("user_id", flat=True))
        Seller.objects.all().delete()
        Customer.objects.all().delete()
        User.objects.filter(id__in=user_ids, is_superuser=False).delete()

    @db_transaction.atomic
    def fill(self):
        sellers = []
        for i, s in enumerate(DEMO_SELLERS, start=1):
            seller = services.open_seller(s["name"], seller_email(i), s["phone"], s["address"], DEMO_PASSWORD)
            for name, price, qty in s["products"]:
                result = seller.add_product(name, price, max(qty, 1))
                assert result.ok, result.message
                if qty == 0:   # one sold-out product, so that badge shows
                    product = seller.find_own(name)
                    assert seller.update_product(product, price, 0).ok
            sellers.append(seller)
        customers = [services.open_customer(c["name"], customer_email(i), c["phone"], c["address"], DEMO_PASSWORD)
                     for i, c in enumerate(DEMO_CUSTOMERS, start=1)]

        # Customer 1: one paid order, with items from both sellers.
        a = customers[0]
        assert a.add_to_cart(sellers[0].find_own("Iphone"), 1).ok
        assert a.add_to_cart(sellers[1].find_own("Keyboard"), 2).ok
        result, _ = a.pay_bill()
        assert result.ok, result.message
        # Customer 2: a cart waiting to be paid.
        b = customers[1]
        assert b.add_to_cart(sellers[0].find_own("Earbuds"), 2).ok
        assert b.add_to_cart(sellers[1].find_own("PC"), 1).ok
