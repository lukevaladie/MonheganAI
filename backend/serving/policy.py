"""Response restrictions apply even when a site omits the iframe sandbox."""
import re
from urllib.parse import urlsplit

from django.conf import settings
from django.http import HttpResponse

from .checks import ScanIssue


def service_origins(values):
    if not isinstance(values, list) or len(values) > 12:
        raise ValueError("Declare up to 12 HTTPS or WSS service origins.")
    result = []
    for value in values:
        if not isinstance(value, str) or not re.fullmatch(r"(?:https|wss)://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?/?", value):
            raise ValueError("Each external service needs an exact HTTPS or WSS origin, without a path or wildcard.")
        origin = urlsplit(value)
        if not origin.hostname or origin.hostname.endswith(".") or origin.port == 0:
            raise ValueError("Choose a valid service hostname and port.")
        result.append(value.rstrip("/").lower())
    return sorted(set(result))


def restricted(response, project, target, origins=()):
    ancestors = "'none'" if project.private else settings.PLATFORM_ORIGIN if target.kind == "draft" else "*"
    relay = settings.PLATFORM_ORIGIN.replace("http", "ws", 1) + "/relay"
    from .addresses import _origin
    matches = _origin(target.label).replace("http", "ws", 1) + "_platform/match/"
    services = " ".join(origins)
    response["Content-Security-Policy"] = (
        "sandbox allow-scripts allow-same-origin allow-pointer-lock; default-src 'self'; "
        "base-uri 'self'; object-src 'none'; form-action 'none'; frame-src 'none'; "
        "script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; "
        f"connect-src 'self' blob: data: {relay} {matches} {services}; img-src 'self' blob: data: {services}; "
        f"media-src 'self' blob: data: {services}; font-src 'self' data:; worker-src 'self' blob:; frame-ancestors {ancestors}; "
        # Peer connections bypass connect-src, so they would let a game reach hosts no moderator approved.
        "webrtc 'block'"
    )
    response["Permissions-Policy"] = (
        "camera=(), microphone=(), geolocation=(), payment=(), usb=(), display-capture=(), hid=(), serial=(), "
        "bluetooth=(), midi=(), clipboard-read=(), idle-detection=(), local-fonts=(), window-management=(), "
        "publickey-credentials-get=(), publickey-credentials-create=(), otp-credentials=(), identity-credentials-get=(), "
        "browsing-topics=(), attribution-reporting=()"
    )
    response["Referrer-Policy"] = "no-referrer"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def unavailable(issue):
    status = 403 if issue.status in {"disabled", "flagged"} else 503
    response = HttpResponse(f"{issue.status.capitalize()}. {issue}", content_type="text/plain; charset=utf-8", status=status)
    response["Cache-Control"] = "no-store"
    if status == 503:
        response["Retry-After"] = "10"
    return response


def checked(view, request, target, project, args, kwargs):
    from .jobs import ensure_review
    from .views import _resolve

    if not project or not target:
        return view(request, *args, **kwargs)
    if request.headers.get("Service-Worker") == "script":
        return restricted(HttpResponse("Service workers are disabled on hosted game origins.", status=403), project, target)
    try:
        store, tree, cache, draft, revision = _resolve(target, project)
        request.game_build = (store, tree, cache, draft, revision)
        request.game_review = ensure_review(project, store, tree, revision, draft=draft, playing=target.kind == "published")
        if target.kind == "published" and request.GET.get("release") and request.GET["release"] != revision:
            return restricted(HttpResponse("The release changed. Reopen the game info page to play the current revision.",
                                          status=409, content_type="text/plain"), project, target)
        response = view(request, *args, **kwargs)
        if request.method != "HEAD" and 200 <= response.status_code < 300:
            from projects.traffic import record_bytes
            size = int(response.get("Content-Length", 0)) if response.streaming else len(response.content)
            record_bytes(project.created_by_id, size)
        if not draft:
            report = f"{settings.PLATFORM_ORIGIN}/arcade/{project.slug}?revision={revision}#report"
            response["Link"] = f'<{report}>; rel="help"; title="Report a game"'
    except ScanIssue as issue:
        response = unavailable(issue)
    review = getattr(request, "game_review", None)
    return restricted(response, project, target, review.origins if review and review.origins_approved else ())
