"""Anonymous play receipts on the games service."""
import json
from pathlib import Path
from uuid import UUID

from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from projects.models import Project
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
        if session.version != 4 or type(game_id) is not int:
            raise ValueError
    except (ValueError, TypeError, KeyError, AttributeError):
        return HttpResponse(status=400)
    game = Project.objects.select_for_update().filter(pk=game_id, slug=target.slug, private=False, suspended=False).exclude(published_sha="").first()
    if game is None:
        raise Http404
    PublicPlay.objects.get_or_create(project=game, session=session)
    return HttpResponse(status=204, headers={"Cache-Control": "no-store"})
