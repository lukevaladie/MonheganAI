"""Signing an agent in through the browser, as an alternative to a pasted token.

The agent registers itself, sends the person to the platform to approve it,
and receives tokens. The MCP SDK runs the protocol; Provider is the storage
and the one decision that is ours: showing the person a page to say yes.
"""

import secrets
from datetime import timedelta

from asgiref.sync import sync_to_async
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    RefreshToken,
    RegistrationError,
    TokenError,
    construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken

from accounts.models import TOKEN_PREFIX
from accounts.models import AccessToken as PersonalToken

from .models import OAuthClient, OAuthGrant, OAuthRequest, hash_token

SCOPE = "games"
REQUEST_LIFETIME = timedelta(minutes=10)
CODE_LIFETIME = timedelta(minutes=5)
ACCESS_LIFETIME = timedelta(hours=1)
REFRESH_LIFETIME = timedelta(days=90)
MAX_CLIENTS = 5000


def _issue(kind, client, user_id, scopes, lifetime, family=None, data=None):
    raw = secrets.token_urlsafe(32)
    grant = OAuthGrant(
        kind=kind, token_hash=hash_token(raw), client=client, user_id=user_id, scopes=scopes,
        data=data or {}, expires_at=timezone.now() + lifetime,
    )
    if family:
        grant.family = family
    grant.save()
    return raw, grant


def _find(kind, raw, client_id=None):
    grants = OAuthGrant.objects.select_related("client").filter(
        kind=kind, token_hash=hash_token(raw), expires_at__gt=timezone.now()
    )
    if client_id is not None:
        grants = grants.filter(client__client_id=client_id)
    return grants.first()


def _token_pair(client, user_id, scopes):
    access, grant = _issue(OAuthGrant.Kind.ACCESS, client, user_id, scopes, ACCESS_LIFETIME)
    refresh, _ = _issue(OAuthGrant.Kind.REFRESH, client, user_id, scopes, REFRESH_LIFETIME, family=grant.family)
    return OAuthToken(
        access_token=access,
        token_type="Bearer",
        expires_in=int(ACCESS_LIFETIME.total_seconds()),
        scope=" ".join(scopes),
        refresh_token=refresh,
    )


# --- what the consent page calls --------------------------------------------


def pending_request(key):
    cutoff = timezone.now() - REQUEST_LIFETIME
    return OAuthRequest.objects.select_related("client").filter(key=key, created_at__gt=cutoff).first()


@transaction.atomic
def answer_request(key, user, allow):
    """Record the person's answer and return the address to send their browser back to."""
    request = pending_request(key)
    if request is None:
        return None
    params = request.params
    request.delete()
    if not allow:
        return construct_redirect_uri(params["redirect_uri"], error="access_denied", state=params["state"])
    code, _ = _issue(OAuthGrant.Kind.CODE, request.client, user.pk, params["scopes"], CODE_LIFETIME, data=params)
    return construct_redirect_uri(params["redirect_uri"], code=code, state=params["state"])


# --- what the MCP SDK calls --------------------------------------------------


class Provider:
    @sync_to_async
    def get_client(self, client_id):
        client = OAuthClient.objects.filter(client_id=client_id).first()
        return OAuthClientInformationFull.model_validate(client.info) if client else None

    @sync_to_async
    def register_client(self, client_info):
        # Registration is open to anyone, so clear out clients that registered and were never approved.
        stale = timezone.now() - timedelta(days=1)
        OAuthClient.objects.filter(created_at__lt=stale, grants__isnull=True).delete()
        if OAuthClient.objects.count() >= MAX_CLIENTS:
            raise RegistrationError("invalid_client_metadata", "No more clients can be registered right now.")
        OAuthClient.objects.create(client_id=client_info.client_id, info=client_info.model_dump(mode="json"))

    @sync_to_async
    def authorize(self, client, params: AuthorizationParams):
        OAuthRequest.objects.filter(created_at__lt=timezone.now() - REQUEST_LIFETIME).delete()
        request = OAuthRequest.objects.create(
            client=OAuthClient.objects.get(client_id=client.client_id),
            params={
                "state": params.state,
                "scopes": params.scopes or [SCOPE],
                "code_challenge": params.code_challenge,
                "redirect_uri": str(params.redirect_uri),
                "redirect_uri_provided_explicitly": params.redirect_uri_provided_explicitly,
                "resource": params.resource,
            },
        )
        return f"{settings.PLATFORM_ORIGIN}/authorize-agent?request={request.key}"

    @sync_to_async
    def load_authorization_code(self, client, authorization_code):
        grant = _find(OAuthGrant.Kind.CODE, authorization_code, client.client_id)
        if grant is None:
            return None
        return AuthorizationCode(
            code=authorization_code,
            scopes=grant.scopes,
            expires_at=grant.expires_at.timestamp(),
            client_id=client.client_id,
            code_challenge=grant.data["code_challenge"],
            redirect_uri=grant.data["redirect_uri"],
            redirect_uri_provided_explicitly=grant.data["redirect_uri_provided_explicitly"],
            resource=grant.data.get("resource"),
            subject=str(grant.user_id),
        )

    @sync_to_async
    @transaction.atomic
    def exchange_authorization_code(self, client, authorization_code):
        grant = _find(OAuthGrant.Kind.CODE, authorization_code.code, client.client_id)
        # Deleting is the test: of two requests with the same code, only one finds a row to delete.
        if grant is None or not OAuthGrant.objects.filter(pk=grant.pk).delete()[0]:
            raise TokenError("invalid_grant", "That code has been used or has expired.")
        return _token_pair(grant.client, grant.user_id, grant.scopes)

    @sync_to_async
    def load_refresh_token(self, client, refresh_token):
        grant = _find(OAuthGrant.Kind.REFRESH, refresh_token, client.client_id)
        if grant is None:
            return None
        return RefreshToken(
            token=refresh_token, client_id=client.client_id, scopes=grant.scopes,
            expires_at=int(grant.expires_at.timestamp()), subject=str(grant.user_id),
        )

    @sync_to_async
    @transaction.atomic
    def exchange_refresh_token(self, client, refresh_token, scopes):
        grant = _find(OAuthGrant.Kind.REFRESH, refresh_token.token, client.client_id)
        if grant is None or not OAuthGrant.objects.filter(family=grant.family).delete()[0]:
            raise TokenError("invalid_grant", "That refresh token has been used or has expired.")
        return _token_pair(grant.client, grant.user_id, [s for s in scopes if s in grant.scopes] or grant.scopes)

    @sync_to_async
    def load_access_token(self, token):
        """Accepts both kinds of bearer token: one from this flow, or a personal token."""
        if token.startswith(TOKEN_PREFIX):
            user = PersonalToken.authenticate(token)
            if user is None:
                return None
            return AccessToken(token=token, client_id=f"user-{user.pk}", scopes=[SCOPE], subject=str(user.pk))
        grant = _find(OAuthGrant.Kind.ACCESS, token)
        if grant is None or not grant.user.is_active:
            return None
        return AccessToken(
            token=token, client_id=grant.client.client_id, scopes=grant.scopes,
            expires_at=int(grant.expires_at.timestamp()), subject=str(grant.user_id),
        )

    @sync_to_async
    def revoke_token(self, token):
        kind = OAuthGrant.Kind.REFRESH if isinstance(token, RefreshToken) else OAuthGrant.Kind.ACCESS
        grant = OAuthGrant.objects.filter(kind=kind, token_hash=hash_token(token.token)).first()
        if grant is not None:
            OAuthGrant.objects.filter(family=grant.family).delete()


def connected_agents(user):
    """The agents holding a live sign-in for this person, newest first."""
    grants = (
        OAuthGrant.objects.filter(user=user, kind=OAuthGrant.Kind.REFRESH, expires_at__gt=timezone.now())
        .select_related("client")
        .order_by("-created_at")
    )
    return [
        {"id": grant.pk, "name": grant.client.name, "connected_at": int(grant.created_at.timestamp())}
        for grant in grants
    ]


def disconnect_agent(user, grant_id):
    grant = OAuthGrant.objects.filter(user=user, pk=grant_id).first()
    if grant is not None:
        OAuthGrant.objects.filter(family=grant.family).delete()


