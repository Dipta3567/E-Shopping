"""
Views: one Python function per page. Each gets the browser's request and
returns a page (render) or sends the browser somewhere else (redirect).

They replace the menus in Main.py:

    main menu (1 Seller Panel, 2 Customer Panel, 3 Exit)   -> home, seller_entry, customer_entry, sign_out
    seller_interface() menu                                -> seller_dashboard, product_edit, product_delete
    customer_InterFace() menu                              -> customer_dashboard, cart_add, cart_remove, customer_pay

The rules are NOT here; they're in models.py, so every page uses the same ones.
"""

from functools import wraps
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth import login, logout
from django.db import IntegrityError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from . import services
from .forms import (AddByNameForm, AddToCartForm, PayForm, PersonForm, ProductEditForm, ProductForm,
                    SignInForm)
from .models import MAX_PRICE, MAX_STOCK, Product, Seller, clean_name, tk

DEMO = {
    "seller_emails": ["seller1@example.com", "seller2@example.com"],
    "customer_emails": ["customer1@example.com", "customer2@example.com"],
    "password": "demo1234",
}


# ----- Who may open which page --------------------------------------------------

def _role_required(attr, entry, who):
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            person = getattr(request.user, attr, None) if request.user.is_authenticated else None
            if person is None:
                messages.info(request, f"Please sign in as {who} first.")
                return redirect(entry)
            return view(request, person, *args, **kwargs)
        return wrapper
    return decorator


seller_required = _role_required("seller", "shop:seller", "a seller")
customer_required = _role_required("customer", "shop:customer", "a customer")


def _url(name, **params):
    """Address of a page with ?tab=... (and anything else) on the end."""
    params = {k: v for k, v in params.items() if v}
    return reverse(name) + ("?" + urlencode(params) if params else "")


def _show(request, result, url):
    """Show a Result as a message and go back to the page (Post/Redirect/Get:
    pressing refresh afterwards won't do it twice)."""
    (messages.success if result.ok else messages.error)(request, result.message)
    return redirect(url)


# ----- Home: the old main menu ------------------------------------------------------

def home(request):
    if request.user.is_authenticated:
        for attr, page in (("seller", "shop:seller_dashboard"), ("customer", "shop:customer_dashboard")):
            if hasattr(request.user, attr):
                return redirect(page)
    return render(request, "shop/home.html", {
        "demo": DEMO,
        "demo_ready": Seller.objects.filter(user__username__in=DEMO["seller_emails"]).exists(),
        "on_shelf": Product.objects.on_shelf().count(),
    })


DASHBOARDS = {"seller": "shop:seller_dashboard", "customer": "shop:customer_dashboard"}
OPEN = {"seller": services.open_seller, "customer": services.open_customer}


def _sign_in_page(request, role):
    """Shared by both panels: 1) Create New Account, 2) Login in Existing Account."""
    tab = request.GET.get("tab", "signin")
    signin_form, signup_form = SignInForm(), PersonForm()

    if request.method == "POST":
        if request.POST.get("action") == "signup":
            tab = "signup"
            signup_form = PersonForm(request.POST)
            if signup_form.is_valid():
                d = signup_form.cleaned_data
                try:
                    person = OPEN[role](d["name"], d["email"], d["phone"], d["address"], d["password1"])
                except IntegrityError:
                    # The same email was signed up a moment ago (e.g. a double click), after
                    # the form had checked it. The database's unique rule stopped it.
                    person = None
                    signup_form.add_error("email", "This email already has an account. Sign in instead, "
                                                   "or use another email.")
                if person is not None:
                    login(request, person.user)
                    # Python: "Account successfully created"
                    messages.success(request, f"Account successfully created. Welcome, {person.name}.")
                    return redirect(DASHBOARDS[role])
        else:
            tab = "signin"
            signin_form = SignInForm(request.POST)
            if signin_form.is_valid():
                person, error = services.sign_in(role, signin_form.cleaned_data["email"],
                                                 signin_form.cleaned_data["password"])
                if person:
                    login(request, person.user)
                    messages.success(request, f"Welcome {person.name}")   # Python: print(f"Welcome {name}")
                    return redirect(DASHBOARDS[role])
                signin_form.add_error(None, error)   # Python: "Invalid Email or Password!!!!"

    if tab not in ("signin", "signup"):
        tab = "signin"
    return render(request, "shop/sign_in.html", {
        "role": role, "tab": tab, "signin_form": signin_form, "signup_form": signup_form,
    })


def seller_entry(request):
    return _sign_in_page(request, "seller")


def customer_entry(request):
    return _sign_in_page(request, "customer")


@require_POST
def sign_out(request):
    """The old 'Exit' option."""
    logout(request)
    messages.info(request, "Thank you! You are signed out.")
    return redirect("shop:home")


# ----- Seller: the old seller_interface() menu ------------------------------------------

SELLER_TABS = [("products", "My products"), ("add", "Add a product"), ("sales", "Sales")]


@seller_required
def seller_dashboard(request, seller):
    tab = request.GET.get("tab", "products")
    if tab not in dict(SELLER_TABS):
        tab = "products"
    form = ProductForm()

    if request.method == "POST" and request.POST.get("action") == "add":   # menu 2: Add Product
        tab = "add"
        form = ProductForm(request.POST)
        if form.is_valid():
            d = form.cleaned_data
            result = seller.add_product(d["name"], d["price"], d["quantity"])
            if result.ok:
                return _show(request, result, _url("shop:seller_dashboard"))
            form.add_error(None, result.message)

    products = list(seller.product_list())   # menu 1: View Products
    seller.refresh_from_db(fields=["earned"])
    return render(request, "shop/seller.html", {
        "seller": seller, "tabs": SELLER_TABS, "tab": tab, "form": form, "products": products,
        "in_stock": sum(1 for p in products if p.quantity > 0),
        "sold_out": sum(1 for p in products if p.quantity == 0),
        "sales": seller.sales()[:200] if tab == "sales" else None,
        "max_price": tk(MAX_PRICE), "max_stock": f"{MAX_STOCK:,}",
    })


def _my_product(seller, pk):
    return get_object_or_404(Product, pk=pk, seller=seller, is_listed=True)


@seller_required
def product_edit(request, seller, pk):
    """New: change a product's price or stock."""
    product = _my_product(seller, pk)
    form = ProductEditForm(request.POST or None, initial={"price": product.price, "quantity": product.quantity})
    if request.method == "POST" and form.is_valid():
        result = seller.update_product(product, form.cleaned_data["price"], form.cleaned_data["quantity"])
        if result.ok:
            return _show(request, result, _url("shop:seller_dashboard"))
        form.add_error(None, result.message)
    return render(request, "shop/product_edit.html", {"product": product, "form": form,
                                                      "in_carts": product.in_carts.count()})


@seller_required
def product_delete(request, seller, pk):
    """Menu 3: Delete Product. A confirm page first (Python deleted at once)."""
    product = _my_product(seller, pk)
    back = _url("shop:seller_dashboard")
    if request.method == "POST":
        return _show(request, seller.delete_product(product), back)
    in_carts = product.in_carts.count()
    return render(request, "shop/confirm.html", {
        "title": f"Delete {product.name}?", "back": back, "button": "Delete it", "danger": True,
        "intro": "It leaves the shop at once. Paid orders keep their copy of it."
                 + (f" It is in {in_carts} customer cart{'s' if in_carts != 1 else ''} now; it will be taken out."
                    if in_carts else ""),
        "rows": [("Product", product.name), ("Price", tk(product.price)), ("On the shelf", product.quantity)],
    })


# ----- Customer: the old customer_InterFace() menu -----------------------------------------

CUSTOMER_TABS = [("shop", "Products"), ("cart", "Cart"), ("orders", "My orders")]


@customer_required
def customer_dashboard(request, customer):
    tab = request.GET.get("tab", "shop")
    if tab not in dict(CUSTOMER_TABS):
        tab = "shop"
    q = clean_name(request.GET.get("q", ""))[:60]
    by_name = AddByNameForm()

    if request.method == "POST" and request.POST.get("action") == "by_name":   # menu 2 as in Python
        tab = "shop"
        by_name = AddByNameForm(request.POST)
        if by_name.is_valid():
            d = by_name.cleaned_data
            result = customer.add_to_cart_by_name(d["name"], d["quantity"])
            if result.ok:
                return _show(request, result, _url("shop:customer_dashboard"))
            by_name.add_error(None, result.message)
            q = d["name"]

    products = Product.objects.on_shelf()   # menu 1: View Products
    if q:
        products = products.filter(name__icontains=q)
    cart = list(customer.cart())             # menu 3: View Cart
    return render(request, "shop/customer.html", {
        "customer": customer, "tabs": CUSTOMER_TABS, "tab": tab, "q": q, "by_name": by_name,
        "products": list(products[:300]) if tab == "shop" else None,
        "shelf_empty": not Product.objects.on_shelf().exists(),
        "cart": cart, "cart_total": sum(r.line_total for r in cart),
        "cart_count": sum(r.quantity for r in cart),
        "orders": customer.orders()[:100] if tab == "orders" else None,
        "add_form": AddToCartForm(),
    })


@customer_required
@require_POST
def cart_add(request, customer, pk):
    """The Add button next to a product (menu 2)."""
    product = get_object_or_404(Product, pk=pk)
    back = _url("shop:customer_dashboard", q=clean_name(request.POST.get("q", ""))[:60])
    form = AddToCartForm(request.POST)
    if not form.is_valid():
        messages.error(request, f"{product.name}: {form.errors['quantity'][0]}")
        return redirect(back)
    return _show(request, customer.add_to_cart(product, form.cleaned_data["quantity"]), back)


@customer_required
@require_POST
def cart_remove(request, customer, pk):
    """New: take something out of the cart (its items go back on the shelf)."""
    product = get_object_or_404(Product, pk=pk)
    return _show(request, customer.remove_from_cart(product), _url("shop:customer_dashboard", tab="cart"))


@customer_required
def customer_pay(request, customer):
    """Menu 4: PayBill. A confirm page shows the bill first."""
    back = _url("shop:customer_dashboard", tab="cart")
    cart = list(customer.cart())
    if not cart:
        messages.info(request, "Your cart is empty.")   # Python "paid" 0 Tk here
        return redirect(back)
    total = sum(r.line_total for r in cart)
    form = PayForm(request.POST or None, initial={"expected_total": total})
    if request.method == "POST":
        if not form.is_valid():
            messages.error(request, "Something went wrong. Please check your cart and try again.")
            return redirect(back)
        result, order = customer.pay_bill(form.cleaned_data["expected_total"])
        if not result.ok:
            return _show(request, result, back)
        messages.success(request, result.message)
        return redirect(_url("shop:customer_dashboard", tab="orders"))
    return render(request, "shop/confirm.html", {
        "title": "Pay the bill", "back": back, "button": f"Pay {tk(total)}", "form": form,
        "intro": "Practice only: no real money moves. Your order is saved and the sellers are paid their part.",
        "lines": cart, "total": total,
    })
