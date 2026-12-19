"""
Forms: they read what was typed, check it, and give clean values to the views.

In the Python program this was int(input(...)) in main.py. A typo there (a letter,
1,000, or just Enter) crashed the program and lost everything; here a bad value
just shows a message under the box.
"""

import re

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password

from .models import MAX_PRICE, MAX_STOCK, NAME_MAX, clean_name

User = get_user_model()


def normalise_email(value):
    """'  Seller1@Example.COM ' -> 'seller1@example.com'.
    (Python compared emails exactly, so capitals stopped you signing in.)"""
    return (value or "").strip().lower()


class WholeNumberField(forms.CharField):
    """A whole number, commas and spaces allowed: '1,500' -> 1500."""

    def __init__(self, low=1, high=MAX_PRICE, what="number", placeholder="", **kwargs):
        self.low, self.high, self.what = low, high, what
        kwargs.setdefault("max_length", 12)
        kwargs.setdefault("widget", forms.TextInput(attrs={
            "inputmode": "numeric", "autocomplete": "off", "placeholder": placeholder}))
        super().__init__(**kwargs)
        self.error_messages["required"] = f"Enter the {what}."

    def clean(self, value):
        text = re.sub(r"[,\s]", "", super().clean(value) or "")
        if re.fullmatch(r"-\d+", text):
            raise forms.ValidationError(f"The {self.what} can't be below {self.low}.")
        if re.fullmatch(r"\d+\.\d+", text):
            raise forms.ValidationError(f"Use a whole number for the {self.what}, like 5.")
        if not re.fullmatch(r"\d+", text):
            raise forms.ValidationError(f"Enter the {self.what} as a number.")
        n = int(text)
        if n < self.low:
            raise forms.ValidationError(f"The {self.what} must be at least {self.low}.")
        if n > self.high:
            raise forms.ValidationError(f"The {self.what} can be at most {self.high:,}.")
        return n


def price_field():
    return WholeNumberField(1, MAX_PRICE, "price", "e.g. 80,000", label="Price (Tk)")


def stock_field(low=1):
    return WholeNumberField(low, MAX_STOCK, "quantity", "e.g. 20", label="Quantity in stock")


def cart_quantity_field():
    return WholeNumberField(1, MAX_STOCK, "quantity", "1", label="Quantity", initial="1")


# ----- Sign in ---------------------------------------------------------------------

class SignInForm(forms.Form):
    email = forms.CharField(label="Email", max_length=100,
                            widget=forms.EmailInput(attrs={"autocomplete": "username", "autofocus": True}))
    password = forms.CharField(label="Password", max_length=128, strip=False,
                               widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))

    def clean_email(self):
        return normalise_email(self.cleaned_data["email"])


# ----- Opening an account ----------------------------------------------------------

class PersonForm(forms.Form):
    """Python asked: name, email, phone, address, then "Create new password" and
    "Re-Enter Password" in a loop that never said what was wrong. It also took an
    empty password and let one email open many accounts."""

    name = forms.CharField(label="Full name", max_length=60)
    email = forms.CharField(label="Email", max_length=100, widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    phone = forms.CharField(label="Phone", max_length=20,
                            widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"}))
    address = forms.CharField(label="Address", max_length=120)
    password1 = forms.CharField(label="Password", strip=False, max_length=128,
                                widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
                                help_text="At least 8 characters, not only numbers, and not a common password.")
    password2 = forms.CharField(label="Type the password again", strip=False, max_length=128,
                                widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def clean_name(self):
        name = clean_name(self.cleaned_data["name"])
        if not name:
            raise forms.ValidationError("Enter a name.")
        return name

    def clean_email(self):
        email = normalise_email(self.cleaned_data["email"])
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
            raise forms.ValidationError("Enter a full email address, like name@example.com.")
        if User.objects.filter(username=email).exists():
            raise forms.ValidationError("This email already has an account. Sign in instead, or use another email.")
        return email

    def clean_phone(self):
        phone = clean_name(self.cleaned_data["phone"])
        if not re.fullmatch(r"\+?[\d\s-]+", phone):
            raise forms.ValidationError("Use digits only, with an optional + at the start.")
        digits = len(re.sub(r"\D", "", phone))
        if digits < 6 or digits > 15:
            raise forms.ValidationError("A phone number has 6 to 15 digits.")
        return phone

    def clean_address(self):
        address = clean_name(self.cleaned_data["address"])
        if not address:
            raise forms.ValidationError("Enter an address.")
        return address

    def clean(self):
        data = super().clean()
        p1, p2 = data.get("password1"), data.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "The two passwords are different. Type the same one twice.")
        elif p1:
            temp_user = User(username=data.get("email") or "", email=data.get("email") or "",
                             first_name=data.get("name") or "")
            try:
                validate_password(p1, temp_user)
            except forms.ValidationError as e:
                self.add_error("password1", e)
        return data


# ----- Seller ------------------------------------------------------------------------

class ProductForm(forms.Form):
    """Python: seller menu 2: "Enter Item Name", "Input Item Quantity", "Input Item Price"."""
    name = forms.CharField(label="Product name", max_length=NAME_MAX,
                           widget=forms.TextInput(attrs={"placeholder": "e.g. Samsung A55"}))
    price = price_field()
    quantity = stock_field()

    def clean_name(self):
        name = clean_name(self.cleaned_data["name"])
        if not name:
            raise forms.ValidationError("Enter the product's name.")
        return name


class ProductEditForm(forms.Form):
    """New: change a product's price or stock (0 means sold out)."""
    price = price_field()
    quantity = stock_field(low=0)


# ----- Customer ----------------------------------------------------------------------

class AddToCartForm(forms.Form):
    """The Add button next to a product."""
    quantity = cart_quantity_field()


class AddByNameForm(forms.Form):
    """Python: customer menu 2: "Enter Item Name", "Input Item Quantity"."""
    name = forms.CharField(label="Item name", max_length=NAME_MAX,
                           widget=forms.TextInput(attrs={"placeholder": "e.g. iphone"}))
    quantity = cart_quantity_field()


class PayForm(forms.Form):
    """The total the customer saw on the confirm page (hidden)."""
    expected_total = forms.IntegerField(min_value=0, widget=forms.HiddenInput)
