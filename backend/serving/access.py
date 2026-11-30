"""Private play across isolated origins. Only the platform reads its login cookie."""
import hashlib
import secrets
from functools import wraps
from urllib.parse import urlencode

from django.conf import settings
from django.core import signing
from django.http import HttpResponse, HttpResponseRedirect
from django.utils import timezone

from projects.models import Membership, PlaySession, Project
from .addresses import _origin, parse_host

CHALLENGE = "play.challenge"
RETURN = "play.return"
ACCESS = "play.access"


def _read(value, salt, seconds):
    try:
        return signing.loads(value or "", salt=salt, max_age=seconds)
    except signing.BadSignature:
        return {}


def _cookie(name):
    return ("__Host-" if settings.PLATFORM_ORIGIN.startswith("https://") else "") + "mgn-" + name


def _set(response, name, value, seconds):
    response.set_cookie(_cookie(name), value, max_age=seconds, secure=settings.PLATFORM_ORIGIN.startswith("https://"),
                        httponly=True, samesite="Lax", path="/")


def _private(response):
    response["Cache-Control"] = "private, no-store"
    response["Referrer-Policy"] = "no-referrer"
    return response


def gated(view):
    @wraps(view)
    def check(request, *args, **kwargs):
        host = request.get_host().split(":")[0].lower().rstrip(".")
        if settings.GAMES_BASE_DOMAIN and request.method in {"GET", "HEAD"}:
            if host == settings.GAMES_BASE_DOMAIN and request.path == "/":
                return HttpResponseRedirect(settings.PLATFORM_ORIGIN + "/arcade")
            if host == settings.SINGLE_GAME_HOST and not request.path.startswith(("/_platform/", "/_assets/")):
                # Move the navigation before issuing a host-bound private play challenge.
                if host != f"{settings.SINGLE_GAME_SLUG}.{settings.GAMES_BASE_DOMAIN}":
                    return HttpResponseRedirect(_origin(settings.SINGLE_GAME_SLUG).rstrip("/") + request.get_full_path())
        target = parse_host(host)
        from .policy import checked
        project = Project.objects.filter(slug=target.slug).first() if target else None
        if project is None:
            from django.http import Http404
            raise Http404
        if project.suspended:
            return _private(HttpResponse("This game is suspended.", status=403))
        if not project.private:
            return checked(view, request, target, project, args, kwargs)
        if request.headers.get("Sec-Fetch-Dest") in {"iframe", "frame"}:
            return _private(HttpResponse("Open the private game in its own tab and sign in.", status=403,
                                         headers={"Content-Security-Policy": "frame-ancestors \'none\'"}))
        label = target.label
        grant = _read(request.COOKIES.get(_cookie("play")), ACCESS, 3600)
        user_id = None
        if grant.get("label") == label:
            user_id = PlaySession.objects.filter(
                pk=grant.get("grant"), membership__project=project, membership__user__is_active=True,
                session__expire_date__gt=timezone.now(),
            ).values_list("membership__user_id", flat=True).first()
        if user_id:
            request.play_user_id = user_id
            request.play_grant_id = grant["grant"]
            return _private(checked(view, request, target, project, args, kwargs))
        if request.method != "GET" or request.path.startswith(("/_platform/", "/_assets/")):
            return _private(HttpResponse("Open the private game and sign in to play.", status=403))
        nonce = secrets.token_urlsafe(32)
        state = signing.dumps({"label": label, "project": project.pk, "path": request.get_full_path(),
                               "challenge": hashlib.sha256(nonce.encode()).hexdigest()}, salt=CHALLENGE)
        response = HttpResponseRedirect(settings.PLATFORM_ORIGIN + "/play-authorize?" + urlencode({"state": state}))
        _set(response, "challenge", nonce, 600)
        return _private(response)
    return check


def authorize(request):
    """Platform endpoint. The return address comes from a game-signed challenge."""
    state = _read(request.GET.get("state"), CHALLENGE, 600)
    if not state:
        return _private(HttpResponse("Reopen the game link to sign in.", status=400))
    if not request.user.is_authenticated:
        return _private(HttpResponseRedirect("/login?" + urlencode({"next": request.get_full_path()})))
    member = Membership.objects.filter(project_id=state["project"], user=request.user).first()
    if not member:
        return _private(HttpResponse("Ask the owner for a play invitation to this private game.", status=403))
    play, _ = PlaySession.objects.get_or_create(membership=member, session_id=request.session.session_key)
    ticket = signing.dumps({**state, "grant": play.pk}, salt=RETURN)
    return _private(HttpResponseRedirect(_origin(state["label"]) + "_platform/enter?" + urlencode({"ticket": ticket})))


def enter(request):
    """Redeem only in the browser and on the game host that started this navigation."""
    state = _read(request.GET.get("ticket"), RETURN, 120)
    nonce = request.COOKIES.get(_cookie("challenge"), "")
    target = parse_host(request.get_host())
    if (not state or not nonce or not target or state["label"] != target.label
            or not secrets.compare_digest(state["challenge"], hashlib.sha256(nonce.encode()).hexdigest())):
        return _private(HttpResponse("Open the original game or room link in this browser.", status=403))
    # Always return to this origin, even for unusual paths starting with two slashes.
    response = HttpResponseRedirect(_origin(state["label"]) + state["path"].lstrip("/"))
    grant = signing.dumps({"label": state["label"], "grant": state["grant"]}, salt=ACCESS)
    _set(response, "play", grant, 3600)
    response.delete_cookie(_cookie("challenge"), path="/", samesite="Lax")
    return _private(response)
