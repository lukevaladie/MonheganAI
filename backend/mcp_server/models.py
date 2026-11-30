"""Storage for the sign-in flow an agent can use instead of pasting a token.

The MCP SDK implements the OAuth endpoints (registration, PKCE, the token
exchange); these tables are what it reads and writes through
mcp_server.oauth.Provider. Codes and tokens are stored only as hashes.
"""

import hashlib
import secrets

from django.conf import settings
from django.db import models


def hash_token(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def _key():
    return secrets.token_urlsafe(24)


class OAuthClient(models.Model):
    """An agent application that registered itself (RFC 7591)."""

    client_id = models.CharField(max_length=100, unique=True)
    info = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def name(self):
        return (self.info.get("client_name") or "An agent")[:80]


class OAuthRequest(models.Model):
    """An authorization request waiting for the person to say yes or no."""

    key = models.CharField(max_length=40, unique=True, default=_key)
    client = models.ForeignKey(OAuthClient, on_delete=models.CASCADE, related_name="+")
    params = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)


class OAuthGrant(models.Model):
    """An authorization code, access token or refresh token issued to a client for a user."""

    class Kind(models.TextChoices):
        CODE = "code"
        ACCESS = "access"
        REFRESH = "refresh"

    kind = models.CharField(max_length=8, choices=Kind.choices)
    token_hash = models.CharField(max_length=64, unique=True)
    client = models.ForeignKey(OAuthClient, on_delete=models.CASCADE, related_name="grants")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="oauth_grants")
    scopes = models.JSONField(default=list)
    # For a code: the PKCE challenge and redirect address it was issued for.
    data = models.JSONField(default=dict)
    # Ties an access token to the refresh token issued with it, so they are revoked together.
    family = models.CharField(max_length=40, default=_key)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
