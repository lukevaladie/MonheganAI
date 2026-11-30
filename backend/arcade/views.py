"""Anonymous play receipts on the games service."""
import json
from pathlib import Path
from uuid import UUID

from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from config import ratelimit
from projects.models import Project
from projects.publishing import database_has_room
from serving.addresses import parse_host
from .models import PublicPlay


def play_script(request):
    path = Path(__file__).with_name("play.js")
    return FileResponse(path.open("rb"), content_type="text/javascript", headers={"Cache-Control": "no-cache"})


@csrf_exempt
@require_POST
@transaction.atomic
def start_play(request):
    target = parse_host(request.get_host())
    if not target or target.kind != "published":
        raise Http404
    if request.headers.get("Origin") != request.build_absolute_uri("/").rstrip("/"):
        return HttpResponse(status=403)
    if request.content_type != "application/json":
        return HttpResponse(status=415)
    try:
        body = request.read(257)
        if len(body) > 256:
            return HttpResponse(status=413)
        data = json.loads(body)
        session = UUID(data["session"])
        game_id = data["game"]
        browser = UUID(data["browser"]) if "browser" in data else None
        seconds = data.get("seconds", 0)
        if browser and browser.version != 4 or type(seconds) is not int or not 0 <= seconds <= 2147483647:
            raise ValueError
        if session.version != 4 or type(game_id) is not int:
            raise ValueError
    except (ValueError, TypeError, KeyError, AttributeError):
        return HttpResponse(status=400)
    game = Project.objects.filter(pk=game_id, slug=target.slug, private=False, suspended=False).exclude(published_sha="").first()
    if game is None:
        raise Http404
    now = timezone.now()
    receipts = PublicPlay.objects.filter(project=game, session=session)
    play = receipts.first()
    if play is None:
        if not ratelimit.hit("new-public-play", ratelimit.request_address(request), 120, 3600):
            return HttpResponse(status=429)
        if not database_has_room():
            return HttpResponse(status=503)
        play, _ = receipts.get_or_create(project=game, session=session,
                                         defaults={"started_at": now, "browser": browser})
    if browser and play.browser == browser and play.started_at:
        # An absolute counter folds retries and overlapping tabs into a single value.
        bounded = min(seconds, max(0, int((now - play.started_at).total_seconds())))
        if bounded > play.active_seconds:
            PublicPlay.objects.filter(pk=play.pk, active_seconds__lt=bounded).update(active_seconds=bounded)
    return HttpResponse(status=204, headers={"Cache-Control": "no-store"})
