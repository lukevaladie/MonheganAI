"""Small fixed-window limits for endpoints outside REST framework's throttles.

Counts live in the configured cache. Keys are hashed, so an address or a
username is never stored in the clear.
"""

import hashlib

from django.conf import settings
from django.core.cache import cache


def client_address(headers, remote):
    """The visitor's address, trusting only what this installation's proxy sets.

    `headers` maps lower-case header names to values. CLIENT_ADDRESS_HEADER names a
    header the hosting edge overwrites with the visitor's address. Without it, the
    address is read from X-Forwarded-For by counting back NUM_PROXIES entries, the
    same rule REST framework applies.
    """
    named = settings.CLIENT_ADDRESS_HEADER
    if named and headers.get(named):
        return headers[named].split(",")[0].strip()
    proxies = settings.REST_FRAMEWORK.get("NUM_PROXIES")
    addresses = [part.strip() for part in headers.get("x-forwarded-for", "").split(",") if part.strip()]
    if proxies and addresses:
        return addresses[-min(proxies, len(addresses))]
    return remote or ""


def request_address(request):
    return client_address({name.lower(): value for name, value in request.headers.items()},
                          request.META.get("REMOTE_ADDR"))


def scope_address(scope):
    """The same answer for a raw ASGI scope, which is all the agent sign-in endpoints receive."""
    headers = {name.decode("latin-1").lower(): value.decode("latin-1") for name, value in scope.get("headers") or []}
    return client_address(headers, (scope.get("client") or ("", 0))[0])


def _key(scope, subject):
    return "limit:" + scope + ":" + hashlib.sha256(str(subject).encode()).hexdigest()


def hit(scope, subject, limit, seconds):
    """Count one event. True while the subject is within its allowance for this window."""
    key = _key(scope, subject)
    if cache.add(key, 1, timeout=seconds):
        return True
    try:
        return cache.incr(key) <= limit
    except ValueError:
        # The window expired between the two calls.
        cache.add(key, 1, timeout=seconds)
        return True


def exceeded(scope, subject, limit):
    """Whether the subject has used its allowance, without counting anything."""
    return (cache.get(_key(scope, subject)) or 0) >= limit
