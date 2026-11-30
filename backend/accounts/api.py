import hashlib
import re

from django.conf import settings
from django.contrib.auth import authenticate, login, logout, password_validation
from django.contrib.auth.tokens import default_token_generator
from django.core.cache import cache
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.middleware.csrf import get_token
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from config import ratelimit
from config.api_auth import PasswordThrottle, ResetThrottle, SignInThrottle
from .mail import send_message, send_reset_link
from .verification import ACCOUNT_TERMS_VERSION, TERMS_VERSION
from workspace.service import WorkspaceError

from .models import AccessToken, User

USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,29}$")
# Failed sign-ins allowed per account, whatever address they come from: (attempts, seconds).
ACCOUNT_FAILURES = (30, 3600)


def _session(request):
    user = request.user if request.user.is_authenticated else None
    connected = False
    if user:
        connected = user.access_tokens.exists() or user.oauth_grants.exists()
    return {
        "platform_admin": bool(user and user.platform_admin),
        "user": {"username": user.username, "email": user.email, "is_staff": user.is_staff,
                 **({"pending_email": user.pending_email} if user.pending_email else {})} if user else None,
        # Whether an agent has ever been given a way in, for the first-run steps.
        "publisher_verified": bool(user and not user.pending_email and user.email and user.verified_email == user.email and user.terms_version == TERMS_VERSION),
        "has_agent": connected,
        "games_domain": settings.GAMES_BASE_DOMAIN,
        "mcp_url": f"{settings.PLATFORM_ORIGIN}/mcp",
        "operator": {"name": settings.OPERATOR_NAME, "email": settings.OPERATOR_EMAIL,
                     "providers": settings.SERVICE_PROVIDERS,
                     "source": settings.SOURCE_URL if settings.SOURCE_URL.startswith("https://") else ""},
        # Staff can confirm that rate limits see each visitor's own address behind the host's proxy.
        **({"seen_address": ratelimit.request_address(request)} if user and user.is_staff else {}),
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
            user = User.objects.create_user(
                username=username, email=email, password=password,
                # The sign-up form says that creating an account accepts the terms and privacy notice.
                account_terms_version=ACCOUNT_TERMS_VERSION, account_terms_accepted_at=timezone.now())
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
    identifier = str(request.data.get("username", "")).strip().lower()[:254]
    if "@" in identifier:
        identifier = User.objects.filter(email__iexact=identifier).values_list("username", flat=True).first() or ""
    # Guesses spread across many addresses are still counted against the account they aim at.
    if identifier and ratelimit.exceeded("sign-in-account", identifier, ACCOUNT_FAILURES[0]):
        return Response({"error": "Too many sign-in attempts for this account. Wait a while or reset your password."},
                        status=429)
    user = authenticate(
        request,
        username=identifier,
        password=str(request.data.get("password", "")),
    )
    if user is None:
        if identifier:
            ratelimit.hit("sign-in-account", identifier, *ACCOUNT_FAILURES)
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
    user.session_generation += 1
    user.pending_email = ""
    user.save(update_fields=["password", "pending_email", "session_generation"])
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
@transaction.atomic
def change_password(request):
    from django.contrib.auth import update_session_auth_hash

    user = User.objects.select_for_update(no_key=True).get(pk=request.user.pk)
    if not user.check_password(str(request.data.get("current", ""))):
        raise WorkspaceError("That is not your current password.")
    new = str(request.data.get("new", ""))
    password_validation.validate_password(new, user)
    user.set_password(new)
    user.save(update_fields=["password"])
    update_session_auth_hash(request, user)  # stay signed in on this browser
    return Response(_session(request))


@api_view(["POST"])
@throttle_classes([PasswordThrottle])
@transaction.atomic
def change_email(request):
    """Move the account to a new address. Publishing pauses until the new address is verified."""
    user = User.objects.select_for_update().get(pk=request.user.pk)
    if not user.check_password(str(request.data.get("current", ""))):
        raise WorkspaceError("That is not your current password.")
    email = str(request.data.get("email") or "").strip().lower()
    validate_email(email)
    if len(email) > 254:
        raise WorkspaceError("Enter an email address of 254 characters or fewer.")
    previous = user.email
    if email == previous:
        raise WorkspaceError("That is already your email address.")
    if User.objects.filter(email__iexact=email).exclude(pk=user.pk).exists():
        raise WorkspaceError("Choose another email address.")
    user.pending_email = email
    user.save(update_fields=["pending_email"])
    if previous:
        send_message(previous, "A new MonheganAI email address was requested",
                     f"The account {user.username} requested a change to {email}. "
                     "Your current address still receives password resets until the new address is verified. "
                     "If you did not request this, reset your password now to cancel the change.")
    request.user.pending_email = email
    return Response(_session(request))


@api_view(["POST"])
@throttle_classes([PasswordThrottle])
@transaction.atomic
def close_account(request):
    """Close the account and remove what identifies its holder.

    The row itself stays, renamed, so games other people still own keep a creator to
    account storage against and history keeps an author. Nothing can sign in to it.
    """
    from gamedata.models import Player
    from projects.models import Invite, Membership, Project, Role
    from workspace.models import Draft, Proposal

    user = User.objects.select_for_update().get(pk=request.user.pk)
    if not user.check_password(str(request.data.get("current", ""))):
        raise WorkspaceError("That is not your current password.")
    if user.is_staff or user.is_superuser:
        raise WorkspaceError("Ask another administrator to remove this account's staff access first.")
    owned = Project.objects.filter(memberships__user=user, memberships__role=Role.OWNER)
    alone = [game.name for game in owned
             if not game.memberships.filter(role=Role.OWNER).exclude(user=user).exists()]
    if alone:
        raise WorkspaceError("Delete these games or make someone else an owner first: " + ", ".join(sorted(alone)[:20]) + ".")
    user.access_tokens.all().delete()
    user.oauth_grants.all().delete()
    Player.objects.filter(user=user).delete()           # saves kept under the account, in every game
    Draft.objects.filter(user=user).delete()
    Proposal.objects.filter(author=user, accepted_sha="").delete()
    Invite.objects.filter(created_by=user, used_at__isnull=True).delete()
    Membership.objects.filter(user=user).delete()       # also ends private-play grants
    user.username = f"closed.{user.pk}"                 # a name sign-up can never produce
    user.email = user.verified_email = user.pending_email = user.first_name = user.last_name = ""
    user.terms_version = user.account_terms_version = ""
    user.terms_accepted_at = user.account_terms_accepted_at = None
    user.is_active = False
    user.set_unusable_password()
    user.save()
    logout(request)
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
