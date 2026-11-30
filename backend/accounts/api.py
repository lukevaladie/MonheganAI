import hashlib
import re

from django.conf import settings
from django.contrib.auth import authenticate, login, logout, password_validation
from django.contrib.auth.tokens import default_token_generator
from django.core.cache import cache
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.middleware.csrf import get_token
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from config.api_auth import PasswordThrottle, ResetThrottle, SignInThrottle
from .mail import send_reset_link
from .verification import TERMS_VERSION
from workspace.service import WorkspaceError

from .models import AccessToken, User

USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,29}$")


def _session(request):
    user = request.user if request.user.is_authenticated else None
    connected = False
    if user:
        connected = user.access_tokens.exists() or user.oauth_grants.exists()
    return {
        "user": {"username": user.username, "email": user.email, "is_staff": user.is_staff} if user else None,
        # Whether an agent has ever been given a way in, for the first-run steps.
        "publisher_verified": bool(user and user.email and user.verified_email == user.email and user.terms_version == TERMS_VERSION),
        "has_agent": connected,
        "games_domain": settings.GAMES_BASE_DOMAIN,
        "mcp_url": f"{settings.PLATFORM_ORIGIN}/mcp",
    }


@api_view(["GET"])
@permission_classes([AllowAny])
def me(request):
    get_token(request)  # makes sure the CSRF cookie is set for the forms that follow
    return Response(_session(request))


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([SignInThrottle])
@transaction.atomic
def signup(request):
    from projects.api import join_invite, open_invite

    invite = open_invite(request.data["invite"], lock=True) if request.data.get("invite") else None
    username = str(request.data.get("username", "")).strip().lower()
    password = str(request.data.get("password", ""))
    email = str(request.data.get("email") or "").strip().lower()
    validate_email(email)
    if len(email) > 254:
        raise WorkspaceError("Enter an email address of 254 characters or fewer.")
    if not USERNAME_RE.fullmatch(username):
        raise WorkspaceError("Use 2 to 30 lowercase letters, numbers, hyphens or underscores for your username.")
    password_validation.validate_password(password, User(username=username, email=email))
    try:
        with transaction.atomic():
            user = User.objects.create_user(username=username, email=email, password=password)
    except IntegrityError:
        raise WorkspaceError("That username or email is already in use.") from None
    if invite:
        join_invite(invite, user)
    login(request, user)
    return Response(_session(request), status=201)


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([SignInThrottle])
def sign_in(request):
    identifier = str(request.data.get("username", "")).strip().lower()
    if "@" in identifier:
        identifier = User.objects.filter(email__iexact=identifier).values_list("username", flat=True).first() or ""
    user = authenticate(
        request,
        username=identifier,
        password=str(request.data.get("password", "")),
    )
    if user is None:
        raise WorkspaceError("Check your sign-in details and try again.")
    login(request, user)
    return Response(_session(request))


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([ResetThrottle])
def request_reset(request):
    email = str(request.data.get("email") or "").strip().lower()
    validate_email(email)
    cooldown = "password-reset:" + hashlib.sha256(email.encode()).hexdigest()
    if cache.add(cooldown, True, timeout=60):
        user = User.objects.filter(email__iexact=email, is_active=True).first()
        if user and user.has_usable_password():
            token = default_token_generator.make_token(user)
            link = f"{settings.PLATFORM_ORIGIN}/reset-password#{user.pk}/{token}"
            if not send_reset_link(user.email, link):
                cache.delete(cooldown)
    return Response(status=204)


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([SignInThrottle])
@transaction.atomic
def confirm_reset(request):
    uid = str(request.data.get("uid", ""))
    user = (User.objects.select_for_update().filter(pk=int(uid), is_active=True).first()
            if re.fullmatch(r"[0-9]{1,18}", uid) else None)
    if not user or not default_token_generator.check_token(user, str(request.data.get("token", ""))):
        raise WorkspaceError("This reset link has expired or was already used. Request a new link.")
    password = str(request.data.get("password") or "")
    password_validation.validate_password(password, user)
    user.set_password(password)
    user.save(update_fields=["password"])
    user.access_tokens.all().delete()
    user.oauth_grants.all().delete()
    from projects.models import PlaySession
    PlaySession.objects.filter(membership__user=user).delete()
    return Response(status=204)


@api_view(["POST"])
@permission_classes([AllowAny])
def sign_out(request):
    logout(request)
    return Response(_session(request))


def _token(token):
    return {
        "id": token.pk,
        "name": token.name,
        "hint": token.hint,
        "created_at": int(token.created_at.timestamp()),
        "last_used_at": int(token.last_used_at.timestamp()) if token.last_used_at else None,
    }


@api_view(["GET", "POST"])
def tokens(request):
    if request.method == "POST":
        name = str(request.data.get("name", "")).strip()[:80] or "Agent"
        token, raw = AccessToken.issue(request.user, name)
        return Response({**_token(token), "token": raw}, status=201)
    return Response([_token(t) for t in request.user.access_tokens.all()])


@api_view(["DELETE"])
def token(request, token_id):
    request.user.access_tokens.filter(pk=token_id).delete()
    return Response(status=204)


@api_view(["POST"])
@throttle_classes([PasswordThrottle])
def change_password(request):
    from django.contrib.auth import update_session_auth_hash

    if not request.user.check_password(str(request.data.get("current", ""))):
        raise WorkspaceError("That is not your current password.")
    new = str(request.data.get("new", ""))
    password_validation.validate_password(new, request.user)
    request.user.set_password(new)
    request.user.save()
    update_session_auth_hash(request, request.user)  # stay signed in on this browser
    return Response(_session(request))


@api_view(["GET", "POST"])
def agent_request(request, key):
    """The page where a person approves an agent that asked to sign in as them."""
    from mcp_server import oauth

    if request.method == "POST":
        redirect = oauth.answer_request(key, request.user, bool(request.data.get("allow")))
        if redirect is None:
            raise WorkspaceError("This request has expired. Start again from your agent.")
        return Response({"redirect": redirect})
    pending = oauth.pending_request(key)
    if pending is None:
        raise WorkspaceError("This request has expired. Start again from your agent.")
    from urllib.parse import urlsplit

    return Response({"agent": pending.client.name, "returns_to": urlsplit(pending.params["redirect_uri"]).netloc})


@api_view(["GET"])
def agents(request):
    from mcp_server import oauth

    return Response(oauth.connected_agents(request.user))


@api_view(["DELETE"])
def agent(request, grant_id):
    from mcp_server import oauth

    oauth.disconnect_agent(request.user, grant_id)
    return Response(status=204)
