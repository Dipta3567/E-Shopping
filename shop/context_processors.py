"""Values every page (template) can use, like the shop's name and who is signed in."""

from django.conf import settings


def shop_context(request):
    user = getattr(request, "user", None)
    me_seller = me_customer = None
    if user is not None and user.is_authenticated:
        me_seller = getattr(user, "seller", None)
        me_customer = getattr(user, "customer", None)
    return {
        "shop_name": settings.SHOP_NAME,
        "me_seller": me_seller,
        "me_customer": me_customer,
        "me_person": me_seller or me_customer,
    }
