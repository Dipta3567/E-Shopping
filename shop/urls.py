"""Which web address opens which view (Python: the menu numbers in Main.py)."""

from django.urls import path

from . import views

app_name = "shop"   # so templates can write {% url 'shop:home' %}

urlpatterns = [
    path("", views.home, name="home"),
    path("sign-out/", views.sign_out, name="sign_out"),
    path("seller/", views.seller_entry, name="seller"),
    path("seller/dashboard/", views.seller_dashboard, name="seller_dashboard"),
    path("seller/products/<int:pk>/edit/", views.product_edit, name="product_edit"),
    path("seller/products/<int:pk>/delete/", views.product_delete, name="product_delete"),
    path("customer/", views.customer_entry, name="customer"),
    path("customer/dashboard/", views.customer_dashboard, name="customer_dashboard"),
    path("customer/cart/add/<int:pk>/", views.cart_add, name="cart_add"),
    path("customer/cart/remove/<int:pk>/", views.cart_remove, name="cart_remove"),
    path("customer/pay/", views.customer_pay, name="customer_pay"),
]
