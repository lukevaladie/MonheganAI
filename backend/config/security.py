"""Platform-wide protections that do not belong to one view."""

from django.http import HttpResponse

from . import ratelimit

ADMIN_SIGN_IN = "/admin/login/"
PER_ADDRESS = (10, 60)        # attempts, seconds
PER_ACCOUNT = (30, 3600)


class AdminSignInLimit:
    """The admin's own sign-in form has no limit of its own, so count attempts here."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == "POST" and request.path == ADMIN_SIGN_IN:
            username = str(request.POST.get("username", "")).strip().lower()[:150]
            address = ratelimit.request_address(request)
            within_address = ratelimit.hit("admin-address", address, *PER_ADDRESS)
            within_account = ratelimit.hit("admin-account", username, *PER_ACCOUNT) if username else True
            if not (within_address and within_account):
                return HttpResponse("Too many sign-in attempts. Wait a while and try again.\n",
                                    status=429, content_type="text/plain")
        return self.get_response(request)
