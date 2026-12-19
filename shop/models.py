"""
Online shop database tables (Django models), and all the rules.

Each class with a table becomes a table in MySQL when you run `migrate`.
They match the classes in the original Python program:

    shop.py         class Shop           -> no table: the database itself is the shop,
                                            and its name comes from SHOP_NAME in .env
    users.py        class user(ABC)      -> class Person          (abstract: no table of its own)
    users.py        class Seller         -> class Seller
    users.py        class Customer       -> class Customer
    ProductItem.py  class Product_Item   -> class Product
    product.py      class Products       -> Product.objects.on_shelf() (the "shelf")
    Orders.py       class Order          -> class CartItem         (one row per product in a cart)
    (new)                                -> class Order and class OrderItem (paid bills, kept forever)

Email and password live in Django's built-in User table (django.contrib.auth),
which stores only a salted hash of the password. Seller and Customer each point
to one User with a OneToOneField.

The methods return a Result instead of print()-ing, and the views show its
message on the page. Every method that changes stock or money runs inside a
database transaction and locks the rows it changes (select_for_update), so two
customers can't both buy the last item. Rows are always locked in the same
order: Customer, then Seller, then Product, then CartItem, so two requests can
never wait for each other forever (a deadlock).
"""

from dataclasses import dataclass

from django.conf import settings
from django.db import models
from django.db import transaction as db
from django.db.models import F, Sum

# ----- The limits (the original program had none) -----------------------------------

MAX_PRICE = 1_000_000      # 10 lakh Taka for one item
MAX_STOCK = 10_000         # items of one product a seller can list
NAME_MAX = 60


@dataclass
class Result:
    """What every action gives back. ok: did it work. message: for the page."""
    ok: bool
    message: str


def tk(n):
    """1234567 -> '12,34,567 Tk' (Bangladeshi grouping)."""
    n = int(n)
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts) + "," + tail
    return ("-" if n < 0 else "") + s + " Tk"


def clean_name(name):
    """'  iphone   15 ' -> 'iphone 15'. Python compared names with .lower(), so
    'IPHONE' found 'Iphone'; here extra spaces don't matter either."""
    return " ".join((name or "").split())


def _whole(value, low, high, what):
    """Last safety check on a number. The forms check it first with friendlier
    messages; this is here so calling a method directly can't skip it.
    (Python took -5 as a quantity and put 5 items BACK on the shelf.)"""
    if isinstance(value, bool) or not isinstance(value, int):
        return f"The {what} must be a whole number."
    if value < low:
        return f"The {what} must be at least {low}."
    if value > high:
        return f"The {what} can be at most {high:,}."
    return None


# ----- People -----------------------------------------------------------------------

class Person(models.Model):
    """Python: class user(ABC) with name, email, address, phone, password.
    abstract = True: no table of its own; Seller and Customer each get these columns.
    Email and password are in the User row (user.username is the email in lower case)."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="%(class)s")
    name = models.CharField(max_length=60)
    phone = models.CharField(max_length=20)
    address = models.CharField(max_length=120)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True

    def __str__(self):
        return self.name

    @property
    def email(self):
        return self.user.email


class Seller(Person):
    """Python: class Seller(user) with product_list and earn."""

    # Python: self.earn. It went up when a customer put an item in the cart, even
    # if they never paid. Here it goes up only when the bill is paid.
    earned = models.BigIntegerField(default=0)

    class Meta:
        db_table = "seller"

    def product_list(self):
        """Python: self.product_list. Products this seller still sells, sold-out ones too."""
        return self.products.filter(is_listed=True).order_by("id")

    def find_own(self, name):
        """One of my listed products by name, capitals ignored."""
        return self.products.filter(is_listed=True, name__iexact=clean_name(name)).first()

    @db.atomic
    def add_product(self, name, price, quantity):
        """Python: Seller.add_product(shop, item) -> shop.shelf.add_product(item).
        Python let a seller list the same name twice, and took 0 or minus prices."""
        name = clean_name(name)
        if not name:
            return Result(False, "Enter the product's name.")
        if len(name) > NAME_MAX:
            return Result(False, f"A product name can be at most {NAME_MAX} characters.")
        error = _whole(price, 1, MAX_PRICE, "price") or _whole(quantity, 1, MAX_STOCK, "quantity")
        if error:
            return Result(False, error)
        Seller.objects.select_for_update().get(pk=self.pk)   # one add at a time per seller
        if self.find_own(name):
            return Result(False, f"You already sell {name}. Change its price or stock in your list instead.")
        Product.objects.create(seller=self, name=name, price=price, quantity=quantity)
        return Result(True, f"{name} added to the shop.")   # Python: "Item Added"

    @db.atomic
    def update_product(self, product, price, quantity):
        """New: change the price, or the stock still on the shelf.
        (Python had no way to restock; a seller had to delete and add again.)"""
        error = _whole(price, 1, MAX_PRICE, "price") or _whole(quantity, 0, MAX_STOCK, "quantity")
        if error:
            return Result(False, error)
        Seller.objects.select_for_update().get(pk=self.pk)
        product = Product.objects.select_for_update().filter(pk=product.pk, seller=self, is_listed=True).first()
        if product is None:
            return Result(False, "Product not found.")
        product.price, product.quantity = price, quantity
        product.save(update_fields=["price", "quantity"])
        return Result(True, f"{product.name} now costs {tk(price)}, with {quantity} on the shelf.")

    @db.atomic
    def delete_product(self, product_or_name):
        """Python: Seller.delete_product(shop, name).
        Python removed the FIRST product with that name from the shelf, even another
        seller's, and left the item in customers' carts so they could still pay for it.
        Here only this seller's product goes, and it leaves every cart. The row stays
        (is_listed=False) so old orders still show what was bought."""
        Seller.objects.select_for_update().get(pk=self.pk)
        if not self.product_list().exists():
            return Result(False, "There are no products.")   # Python: "There are no products"
        if isinstance(product_or_name, Product):
            product = self.products.filter(pk=product_or_name.pk, is_listed=True).first()
        else:
            product = self.find_own(product_or_name)
        if product is None:
            return Result(False, "Product not found.")       # Python: "Product not found"
        product = Product.objects.select_for_update().get(pk=product.pk)
        product.is_listed = False
        product.save(update_fields=["is_listed"])
        removed = CartItem.objects.filter(product=product).delete()[0]
        note = f" It was taken out of {removed} cart{'s' if removed != 1 else ''}." if removed else ""
        return Result(True, f"{product.name} deleted.{note}")    # Python: "Item Deleted"

    def sales(self):
        """New: every item of mine that was paid for, newest first."""
        return OrderItem.objects.filter(seller=self).select_related("order", "order__customer").order_by("-id")


class Customer(Person):
    """Python: class Customer(user) with cart = Order()."""

    class Meta:
        db_table = "customer"

    # ----- Cart (Python: Orders.py class Order) -----

    def cart(self):
        return self.cart_items.select_related("product", "product__seller").order_by("id")

    def cart_count(self):
        return self.cart_items.aggregate(n=Sum("quantity"))["n"] or 0

    def cart_total(self):
        """Python: Order.total_price, sum(item.price * quantity). The current price is used."""
        return sum(row.line_total for row in self.cart())

    @db.atomic
    def add_to_cart(self, product, quantity):
        """Python: Customer.add_to_cart(shop, item_name, quan).
        The items are taken off the shelf straight away (as in Python), so two
        customers can't put the last one in their carts. They go back on the shelf
        if the customer removes them."""
        error = _whole(quantity, 1, MAX_STOCK, "quantity")   # Python took 0 and -5
        if error:
            return Result(False, error)
        Customer.objects.select_for_update().get(pk=self.pk)
        product = Product.objects.select_for_update().filter(pk=product.pk, is_listed=True).first()
        if product is None:
            return Result(False, "Item not found.")          # Python: "Item Not Found"
        if quantity > product.quantity:                       # Python: "Item Quantity exceeded !!!"
            if product.quantity == 0:
                return Result(False, f"{product.name} is sold out.")
            return Result(False, f"Only {product.quantity} {product.name} left. You asked for {quantity}.")
        row, _ = CartItem.objects.get_or_create(customer=self, product=product, defaults={"quantity": 0})
        row.quantity = F("quantity") + quantity
        row.save(update_fields=["quantity"])
        product.quantity -= quantity
        product.save(update_fields=["quantity"])
        return Result(True, f"Added {quantity} {product.name} to your cart.")   # Python: "Item Added!!"

    def add_to_cart_by_name(self, name, quantity):
        """Python asked "Enter Item Name". Several sellers can sell the same name
        now, so if more than one has it in stock, the customer picks with a button."""
        matches = list(Product.objects.on_shelf().filter(name__iexact=clean_name(name)))
        if not matches:
            if Product.objects.filter(is_listed=True, name__iexact=clean_name(name)).exists():
                return Result(False, f"{clean_name(name)} is sold out.")
            return Result(False, "Item not found.")
        if len(matches) > 1:
            return Result(False, f"{len(matches)} sellers sell {matches[0].name}. "
                                 f"Press Add on the one you want in the list below.")
        return self.add_to_cart(matches[0], quantity)

    @db.atomic
    def remove_from_cart(self, product):
        """New: Python's Order.remove(item) was never on the menu. The items go
        back on the shelf."""
        Customer.objects.select_for_update().get(pk=self.pk)
        product = Product.objects.select_for_update().get(pk=product.pk)
        row = self.cart_items.select_for_update().filter(product_id=product.pk).first()
        if row is None:
            return Result(False, "That item isn't in your cart.")
        if product.is_listed:
            product.quantity = F("quantity") + row.quantity
            product.save(update_fields=["quantity"])
        row.delete()
        return Result(True, f"Took {product.name} out of your cart.")

    @db.atomic
    def pay_bill(self, expected_total=None):
        """Python: Customer.pay_bill(): "Total Bill X paid successfully", then cart.clear().
        Python "paid" an empty cart (0 Tk). Here the bill is saved as an Order with
        its items, and each seller earns their part now (Python paid sellers when the
        item went in the cart). expected_total is the total the customer saw on the
        confirm page; if a seller changed a price since, nothing is paid."""
        Customer.objects.select_for_update().get(pk=self.pk)
        seller_ids = sorted(set(self.cart_items.values_list("product__seller_id", flat=True)))
        list(Seller.objects.select_for_update().filter(pk__in=seller_ids).order_by("id"))
        rows = list(self.cart_items.select_for_update().select_related("product", "product__seller").order_by("id"))
        if not rows:
            return Result(False, "Your cart is empty."), None
        total = sum(r.line_total for r in rows)
        if expected_total is not None and expected_total != total:
            return Result(False, f"A price changed. Your total is now {tk(total)}. Check your cart and pay again."), None
        order = Order.objects.create(customer=self, total=total)
        for r in rows:
            OrderItem.objects.create(order=order, product=r.product, seller=r.product.seller,
                                     product_name=r.product.name, price=r.product.price, quantity=r.quantity,
                                     line_total=r.line_total)
        per_seller = {}
        for r in rows:
            per_seller[r.product.seller_id] = per_seller.get(r.product.seller_id, 0) + r.line_total
        for seller_id in sorted(per_seller):
            Seller.objects.filter(pk=seller_id).update(earned=F("earned") + per_seller[seller_id])
        self.cart_items.all().delete()
        return Result(True, f"Total bill {tk(total)} paid successfully. Your order number is {order.number}."), order

    def orders(self):
        return self.order_set.prefetch_related("items").order_by("-id")


# ----- Products ---------------------------------------------------------------------

class ProductQuerySet(models.QuerySet):
    def on_shelf(self):
        """Python: Products.view_products() showed items with quantity > 0."""
        return self.filter(is_listed=True, quantity__gt=0).select_related("seller").order_by("id")


class Product(models.Model):
    """Python: class Product_Item(name, price, quan). Python kept the same object in
    the shop's shelf list AND the seller's product_list; here there is one row,
    and seller says whose it is."""

    seller = models.ForeignKey(Seller, on_delete=models.PROTECT, related_name="products")
    name = models.CharField(max_length=NAME_MAX)
    price = models.PositiveIntegerField()
    # How many are still on the shelf. Items in carts are already taken off (as in Python).
    quantity = models.PositiveIntegerField()
    # False once the seller deletes it. The row stays for old orders.
    is_listed = models.BooleanField(default=True)
    added_at = models.DateTimeField(auto_now_add=True)

    objects = ProductQuerySet.as_manager()

    class Meta:
        db_table = "product"
        indexes = [models.Index(fields=["is_listed", "name"])]

    def __str__(self):
        return f"{self.name} ({self.seller.name})"


class CartItem(models.Model):
    """Python: Order.items, a dict {item: quantity}. One row per product in a cart."""

    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="cart_items")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="in_carts")
    quantity = models.PositiveIntegerField()
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "cart_item"
        constraints = [models.UniqueConstraint(fields=["customer", "product"], name="one_row_per_product_per_cart")]

    @property
    def line_total(self):
        return self.product.price * self.quantity


class Order(models.Model):
    """New: a paid bill. Python cleared the cart and forgot it."""

    customer = models.ForeignKey(Customer, on_delete=models.PROTECT)
    total = models.BigIntegerField()
    paid_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "shop_order"   # "order" is a word MySQL keeps for itself

    @property
    def number(self):
        return f"ORD-{self.pk:06d}"

    def __str__(self):
        return self.number


class OrderItem(models.Model):
    """One line of a paid bill. The name and price are copied, so the bill stays the
    same even if the seller later changes the price or deletes the product."""

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, related_name="+")
    seller = models.ForeignKey(Seller, on_delete=models.PROTECT, related_name="+")
    product_name = models.CharField(max_length=NAME_MAX)
    price = models.PositiveIntegerField()
    quantity = models.PositiveIntegerField()
    line_total = models.BigIntegerField()

    class Meta:
        db_table = "order_item"
