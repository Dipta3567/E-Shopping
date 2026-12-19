"""Shows the tables on Django's built-in admin site (/django-admin/), for looking
inside the database."""

from django.contrib import admin

from .models import CartItem, Customer, Order, OrderItem, Product, Seller


@admin.register(Seller)
class SellerAdmin(admin.ModelAdmin):
    list_display = ("name", "email", "phone", "earned")
    search_fields = ("name", "user__email")


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("name", "email", "phone", "address")
    search_fields = ("name", "user__email")


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "seller", "price", "quantity", "is_listed")
    list_filter = ("is_listed",)
    search_fields = ("name",)


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("number", "customer", "total", "paid_at")
    inlines = [OrderItemInline]


admin.site.register(CartItem)
