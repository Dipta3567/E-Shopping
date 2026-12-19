"""
Opening accounts and signing in. Used by the views and by the seed_demo command.

Python: Shop.Create_Seller_Account, Create_Customer_Account, Login_seller_account
and Customer_Login in shop.py.
"""

import time

from django.contrib.auth import authenticate, get_user_model
from django.core.cache import cache
from django.db import transaction as db

from .models import Customer, Seller

User = get_user_model()

MAX_TRIES = 3       # wrong passwords before the form waits (Python had no limit)
LOCK_SECONDS = 30


def _new_user(email, name, password):
    """Django's User row. The username is the email in lower case, so an email can
    only be used once. (Python's `if user not in self.customer` compared whole
    objects, which are always new, so the same email could sign up again and again.)
    set_password() keeps only a salted hash, never the password itself."""
    user = User(username=email, email=email, first_name=name[:150])
    user.set_password(password)
    user.save()
    return user


@db.atomic
def open_seller(name, email, phone, address, password):
    """Python: Shop.Create_Seller_Account(user)."""
    user = _new_user(email, name, password)
    return Seller.objects.create(user=user, name=name, phone=phone, address=address)


@db.atomic
def open_customer(name, email, phone, address, password):
    """Python: Shop.Create_Customer_Account(user)."""
    user = _new_user(email, name, password)
    return Customer.objects.create(user=user, name=name, phone=phone, address=address)


# ----- Signing in, with a short wait after 3 wrong tries ---------------------------

def _key(role, email):
    return f"shop-signin:{role}:{email}"


def sign_in(role, email, password):
    """role is "seller" or "customer". Returns (person, error).
    Python: Login_seller_account / Customer_Login, which printed "User Not Found"."""
    key = _key(role, email)
    state = cache.get(key) or {"tries": 0, "locked_until": 0}
    now = time.time()
    if state["locked_until"] > now:
        wait = int(state["locked_until"] - now + 0.999)
        return None, f"Too many wrong tries. Please wait {wait} seconds and try again."
    if state["locked_until"]:
        state = {"tries": 0, "locked_until": 0}

    user = authenticate(username=email, password=password) if email and password else None
    person = getattr(user, role, None) if user is not None else None
    if person is not None:
        cache.delete(key)
        return person, None

    state["tries"] += 1
    if state["tries"] >= MAX_TRIES:
        state["locked_until"] = now + LOCK_SECONDS
        cache.set(key, state, LOCK_SECONDS + 5)
        return None, f"Too many wrong tries. Please wait {LOCK_SECONDS} seconds and try again."
    cache.set(key, state, 15 * 60)
    left = MAX_TRIES - state["tries"]
    return None, (f"Wrong email or password for a {role} account. "
                  f"{left} {'try' if left == 1 else 'tries'} left before a short wait.")
