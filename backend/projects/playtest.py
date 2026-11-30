import re
from urllib.parse import urlsplit, parse_qs
from django.conf import settings
from django.core import signing
from django.db import transaction
from django.http import Http404
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from config.api_auth import ByAddress

from serving.jobs import revision_status
from serving.models import PlayerNote
from workspace import service
from .models import Project


class NoteThrottle(ByAddress, UserRateThrottle):
    scope = "game-notes"
    rate = "12/hour"


def playable_project(request, slug):
    game = Project.objects.filter(slug=slug).first()
    if not game or game.suspended or (game.private and not game.membership_for(request.user)):
        raise Http404
    return game


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([NoteThrottle])
def report_target(request):
    from serving.addresses import parse_host
    try:
        url = urlsplit(str(request.data.get("link", ""))[:4096])
        target = parse_host(url.hostname or "")
    except ValueError:
        raise service.WorkspaceError("Enter a complete game link.") from None
    if url.scheme not in {"https", "http"} or url.username or url.password:
        raise service.WorkspaceError("Enter a complete game link.")
    params = parse_qs(url.query)
    if target and target.kind in {"published", "checkpoint"}:
        slug = target.slug
        revision = target.value or params.get("release", [""])[0]
    elif url.netloc == urlsplit(settings.PLATFORM_ORIGIN).netloc and re.fullmatch(r"/arcade/[a-z0-9-]+/?", url.path):
        slug = url.path.strip("/").split("/")[1]
        revision = params.get("revision", [""])[0]
    else:
        raise service.WorkspaceError("Use the game's published link, checkpoint link or game info page.")
    game = playable_project(request, slug)
    sha = service.resolve_checkpoint(game, revision or game.published_sha)
    return Response({"path": f"/arcade/{game.slug}?revision={sha}#report"})


def note_ticket(game, sha):
    return signing.dumps([game.pk, sha], salt="playtest-revision")


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([NoteThrottle])
@transaction.atomic
def submit(request, slug):
    game = playable_project(request, slug)
    game = Project.objects.select_for_update().get(pk=game.pk)
    if game.private and not game.membership_for(request.user):
        raise Http404
    try:
        game_id, sha = signing.loads(request.data.get("ticket", ""), salt="playtest-revision", max_age=86400)
    except (signing.BadSignature, ValueError, TypeError):
        raise service.WorkspaceError("Reopen the info page for the revision you tried, then send the note.") from None
    if game_id != game.pk:
        raise Http404
    kind = request.data.get("kind")
    if kind not in ("feedback", "report") or (kind == "feedback" and not game.feedback_enabled):
        raise service.WorkspaceError("The creator is not accepting playtest feedback.")
    body = request.data.get("body")
    if not isinstance(body, str) or not 0 < len(body.strip()) <= 2000 or "\x00" in body:
        raise service.WorkspaceError("Write a note between 1 and 2,000 characters.")
    note = PlayerNote.objects.create(project=game, revision=sha, kind=kind, body=body.strip())
    if kind == "report":
        from serving.moderation import notify_report
        transaction.on_commit(lambda: notify_report(note.pk), robust=True)
    return Response({"received": True}, status=201)


def owner_notes(user, slug, before=None):
    project, member = service.get_project(user, slug)
    service.require(member, "can_manage", "read player feedback", authoring=False)
    notes = PlayerNote.objects.filter(project=project, kind="feedback")
    if before:
        try:
            notes = notes.filter(pk__lt=int(before))
        except (TypeError, ValueError):
            raise service.WorkspaceError("Use the last note ID as the cursor.") from None
    return list(notes.order_by("-pk").values("id", "revision", "created_at", "body")[:50])


@api_view(["GET"])
def feedback(request, slug):
    return Response(owner_notes(request.user, slug, request.GET.get("before")))


@api_view(["GET", "POST"])
def scan_status(request, slug, revision):
    project, member = service.get_project(request.user, slug)
    service.require(member, "can_edit", "check a revision")
    sha = service.resolve_checkpoint(project, revision)
    return Response(revision_status(project, sha, retry=request.method == "POST"))
