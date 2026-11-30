"""What a running game can ask of the platform, from its own address.

These routes live on the games domain under /_platform/, so a game calls them
without crossing origins. Which game and which data environment a request
belongs to comes from the host name, never from what the game sends.
"""

import json
import re
import secrets
from functools import wraps
from urllib.parse import urlsplit

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.http import FileResponse, Http404, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from accounts.models import User
from config import ratelimit
from projects.models import Project
from serving.addresses import parse_host

from . import tokens
from .models import Environment, Player, StoreEntry

KEY_RE = re.compile(r"^[\w.\-:/]{1,120}$")
ROOM_RE = re.compile(r"^[\w\-]{1,60}$")
MAX_VALUE_BYTES = 64 * 1024
MAX_KEYS = {"player": 200, "game": 2000}
# Per visitor address: (events, seconds). Sized for a classroom sharing one address; the byte limits do the bounding.
WRITES_PER_ADDRESS = (1200, 60)
NEW_GUESTS_PER_ADDRESS = (240, 3600)
SDK_PATH = settings.BASE_DIR.parent / "sdk" / "monhegan.js"


def _error(status, message):
    return JsonResponse({"error": message}, status=status)


def _game(request):
    """The game and data environment a request's host name refers to.

    The address has to be one that serves a game: a published game, a draft
    with its key, or an existing checkpoint. Knowing a game's name is not
    enough to reach its data.
    """
    from serving.views import _resolve

    target = parse_host(request.get_host())
    if target is None:
        raise Http404("There is no game at this address.")
    _resolve(target)
    project = Project.objects.get(slug=target.slug)
    environment = Environment.LIVE if target.kind == "published" else Environment.TEST
    return project, environment, target.label


def _body(request):
    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _player_from(token, project, environment):
    """The player a token names. A guest who has saved nothing yet exists only in the token."""
    found = tokens.read_player_token(token, project, environment)
    if found is None:
        return None
    public_id, name = found
    saved = Player.objects.filter(project=project, public_id=public_id).first()
    return saved or Player(project=project, public_id=public_id, name=name[:40] or "Guest")


def _saved(player):
    """Give a guest their row, the first time something has to point at it."""
    if player.pk is None:
        player, _ = Player.objects.get_or_create(
            project=player.project, public_id=player.public_id, defaults={"name": player.name}
        )
    return player


def as_player(view):
    """Requires the player token the SDK got from /_platform/session."""

    @csrf_exempt
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        project, environment, label = _game(request)
        scheme, _, token = request.headers.get("Authorization", "").partition(" ")
        player = _player_from(token, project, environment) if scheme.lower() == "bearer" else None
        if player is None or (project.private and player.user_id != getattr(request, "play_user_id", None)):
            return _error(401, "Start a session first.")
        request.game = (project, environment, label)
        return view(request, player, *args, **kwargs)

    return wrapped


def sdk(request):
    from serving.versions import release
    response = FileResponse(release(request.game_review).sdk.open("rb"), content_type="text/javascript; charset=utf-8")
    response["Cache-Control"] = "no-cache"
    return response


@csrf_exempt
def session(request):
    """Return the player for this browser, creating a guest if it has none."""
    if request.method != "POST":
        return _error(405, "Use POST.")
    project, environment, _label = _game(request)
    body = _body(request)

    player = None
    user_id = tokens.read_handoff_token(body.get("handoff"), project, environment)
    if project.private:
        user_id = request.play_user_id
    user = User.objects.filter(pk=user_id, is_active=True).first() if user_id else None
    if user is not None:
        player, _ = Player.objects.get_or_create(project=project, user=user, defaults={"name": user.username})
    if player is None:
        player = _player_from(body.get("token"), project, environment)
    if player is None:
        # Not saved: a visit alone writes nothing to the database.
        player = Player(project=project, name=f"Guest {secrets.randbelow(9000) + 1000}")
    return JsonResponse(
        {"token": tokens.player_token(player, environment), "player": player.describe(), "environment": environment}
    )


@as_player
def rename(request, player):
    if request.method != "PUT":
        return _error(405, "Use PUT.")
    name = " ".join(str(_body(request).get("name", "")).split())[:40]
    if not name:
        return _error(400, "Give a name.")
    player = _saved(player)
    player.name = name
    player.save(update_fields=["name"])
    return JsonResponse({"player": player.describe(), "token": tokens.player_token(player, request.game[1])})


def _entries(request, player, scope):
    project, environment, _label = request.game
    entries = StoreEntry.objects.filter(project=project, environment=environment)
    if scope == "game":
        return entries.filter(player__isnull=True)
    return entries.filter(player=player) if player.pk else entries.none()


@as_player
def store_keys(request, player, scope):
    if scope not in MAX_KEYS:
        raise Http404
    return JsonResponse({"keys": list(_entries(request, player, scope).order_by("key").values_list("key", flat=True))})


@as_player
def store_entry(request, player, scope, key):
    if scope not in MAX_KEYS:
        raise Http404
    if not KEY_RE.match(key):
        return _error(400, "Keys are 1 to 120 letters, digits and . - _ : / characters.")
    entries = _entries(request, player, scope)

    if request.method == "GET":
        entry = entries.filter(key=key).first()
        return JsonResponse({"found": entry is not None, "value": entry.value if entry else None})

    if request.method == "DELETE":
        entries.filter(key=key).delete()
        return JsonResponse({"found": False, "value": None})

    if request.method != "PUT":
        return _error(405, "Use GET, PUT or DELETE.")
    if len(request.body) > MAX_VALUE_BYTES + 64:
        return _error(413, f"A value can be at most {MAX_VALUE_BYTES} bytes of JSON.")
    body = _body(request)
    if "value" not in body:
        return _error(400, 'Send {"value": ...}.')
    if b"\\u0000" in request.body:
        return _error(400, "Values cannot contain the NUL character.")
    if body["value"] is None:
        # Saving nothing is the same as removing the key.
        entries.filter(key=key).delete()
        return JsonResponse({"found": False, "value": None})
    project, environment, _label = request.game
    address = ratelimit.request_address(request)
    if not ratelimit.hit("store-write", address, *WRITES_PER_ADDRESS):
        return _error(429, "This game is saving too often. Wait a moment and try again.")
    if scope == "player" and player.pk is None and not ratelimit.hit("store-guest", address, *NEW_GUESTS_PER_ADDRESS):
        # A guest's first save creates their row. One address cannot mint them without end.
        return _error(429, "Too many new players are saving from this network. Try again later.")
    size = len(request.body)
    owner = _saved(player) if scope == "player" else None
    entries = _entries(request, owner or player, scope)
    scope_limit = settings.STORE_PLAYER_BYTES if scope == "player" else settings.STORE_SHARED_BYTES
    try:
        with transaction.atomic():
            entry = entries.select_for_update().filter(key=key).first()
            growth = size - (entry.size if entry else 0)
            if growth > 0:
                # Shrinking or replacing a value always works, so a full store can be tidied.
                used = entries.aggregate(total=Sum("size"))["total"] or 0
                if used + growth > scope_limit:
                    return _error(413, f"This store is full ({scope_limit} bytes). Remove or shrink saved values.")
                if not _game_has_room(project, growth):
                    return _error(413, "This game has used its save storage. Ask its creator to remove old data.")
            if entry is None:
                if entries.count() >= MAX_KEYS[scope]:
                    return _error(409, f"This store is full ({MAX_KEYS[scope]} keys).")
                entry = StoreEntry(project=project, environment=environment, player=owner, key=key)
            entry.value, entry.size = body["value"], size
            entry.save()
    except IntegrityError:
        # Two first writes to the same key raced; the other one created it.
        entries.filter(key=key).update(value=body["value"], size=size)
    return JsonResponse({"found": True, "value": body["value"]})


def _game_has_room(project, growth):
    """Whether one game's saves, across every player and both environments, stay within its allowance.

    The total is refreshed at most every half minute, so it can lag slightly behind the newest writes.
    """
    from projects.publishing import database_has_room
    if not database_has_room():
        return False
    key = f"store-bytes-{project.pk}"
    used = cache.get(key)
    if used is None:
        used = StoreEntry.objects.filter(project=project).aggregate(total=Sum("size"))["total"] or 0
        cache.set(key, used, 30)
    if used + growth > settings.STORE_GAME_BYTES:
        return False
    cache.set(key, used + growth, 30)
    return True


@as_player
def room_ticket(request, player):
    """Hand out a ticket for the relay, which runs on the platform service."""
    if request.method != "POST":
        return _error(405, "Use POST.")
    room = str(_body(request).get("room", ""))
    if not ROOM_RE.match(room):
        return _error(400, "Room names are 1 to 60 letters, digits, hyphens or underscores.")
    _project, _environment, label = request.game
    platform = urlsplit(settings.PLATFORM_ORIGIN)
    scheme = "wss" if platform.scheme == "https" else "ws"
    revision = request.game_review.revision
    loaded = _body(request).get("revision")
    if loaded and loaded != revision:
        return _error(409, "This game changed. Reload to join the new release.")
    ticket = tokens.room_ticket(player, label, room, getattr(request, "play_grant_id", None), revision, _project.created_by_id)
    return JsonResponse({"url": f"{scheme}://{platform.netloc}/relay", "ticket": ticket})
