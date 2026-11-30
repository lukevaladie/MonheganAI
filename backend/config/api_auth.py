from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import ParseError
from rest_framework.parsers import JSONParser
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle


class SessionAuth(SessionAuthentication):
    """Session login, with the CSRF check applied to signed-out requests too.

    Stock DRF only checks CSRF once someone is signed in, which would leave
    the sign-in and sign-up forms unprotected.
    """

    def authenticate(self, request):
        self.enforce_csrf(request)
        return super().authenticate(request)


class ByAddress:
    """Counts by the visitor's address as this installation's proxy reports it."""

    def get_ident(self, request):
        from . import ratelimit
        return ratelimit.request_address(request)


class SignInThrottle(ByAddress, AnonRateThrottle):
    """Slows down password guessing: attempts are counted per address.

    The stock throttle ignores anyone who is signed in, which would let an
    account holder guess at other accounts without limit. This one counts
    every caller by address.
    """

    rate = "20/min"
    scope = "sign-in"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class ResetThrottle(ByAddress, UserRateThrottle):
    rate = "5/hour"
    scope = "password-reset"


class PasswordThrottle(ByAddress, UserRateThrottle):
    """The same, for someone already signed in who is asked for their current password."""

    rate = "10/min"
    scope = "password"


class ObjectParser(JSONParser):
    """Every endpoint reads named fields, so a body that is not a JSON object is refused up front."""

    def parse(self, stream, media_type=None, parser_context=None):
        data = super().parse(stream, media_type, parser_context)
        if not isinstance(data, dict):
            raise ParseError("Send a JSON object.")
        return data
