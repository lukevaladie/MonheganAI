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


class SignInThrottle(AnonRateThrottle):
    """Slows down password guessing: attempts are counted per address."""

    rate = "20/min"
    scope = "sign-in"


class ResetThrottle(UserRateThrottle):
    rate = "5/hour"
    scope = "password-reset"


class PasswordThrottle(UserRateThrottle):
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
