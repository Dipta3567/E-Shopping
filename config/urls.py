"""The project's main list of web addresses.

Everything for the shop is in shop/urls.py. /django-admin/ is Django's own
built-in admin site (for a superuser made with `python manage.py createsuperuser`),
for looking inside the tables.
"""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("django-admin/", admin.site.urls),
    path("", include("shop.urls")),
]
