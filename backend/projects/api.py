from urllib.parse import quote

from django.conf import settings

from django.db import transaction
from django.db.models import Count, Q, Sum
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from serving.addresses import checkpoint_url, published_url
from workspace import service
from workspace.service import WorkspaceError

from .models import Invite, Membership, Project, Role


@api_view(["GET"])
def creator_limits(request):
    from accounts.models import HostingLimits
    from .models import PublisherUsage
    from .publishing import storage_bytes
    limits = HostingLimits.for_creator(request.user)
    today = timezone.localdate()
    monthly = PublisherUsage.objects.filter(owner=request.user, day__range=(today.replace(day=1), today))
    usage = monthly.aggregate(monthly_scans=Sum("scans"), traffic=Sum("traffic_bytes"),
                              daily_scans=Sum("scans", filter=Q(day=today)),
                              uploads=Sum("uploads", filter=Q(day=today)))
    games = Project.objects.filter(created_by=request.user)
    visible = list(games.filter(memberships__user=request.user, memberships__role__in=[Role.CONTRIBUTOR, Role.EDITOR, Role.OWNER])
                   .order_by("name", "pk").values("pk", "name", "slug"))
    ids = [game["pk"] for game in visible]
    # Aggregate separately so a game's players and invitations cannot multiply each other's rows.
    joined = dict(Membership.objects.filter(project_id__in=ids).exclude(role=Role.PLAYER).exclude(user=request.user)
                  .values("project_id").annotate(n=Count("pk")).values_list("project_id", "n"))
    reserved = dict(Invite.objects.filter(project_id__in=ids, used_at__isnull=True).exclude(role=Role.PLAYER)
                    .values("project_id").annotate(n=Count("pk")).values_list("project_id", "n"))
    return Response({
        "games": {"used": games.count(), "limit": limits.games},
        "storage": {"used": storage_bytes(request.user.pk), "limit": limits.storage_bytes},
        "uploads": {"used": usage["uploads"] or 0, "limit": limits.daily_uploads},
        "daily_scans": {"used": usage["daily_scans"] or 0, "limit": limits.daily_scans},
        "monthly_scans": {"used": usage["monthly_scans"] or 0, "limit": limits.monthly_scans},
        "collaborator_limit": limits.collaborators,
        "projects": [{"name": game["name"], "slug": game["slug"], "collaborators": joined.get(game["pk"], 0),
                      "reserved": reserved.get(game["pk"], 0)} for game in visible],
        "relay_rooms": limits.relay_rooms,
        "server_matches": limits.server_matches,
        "monthly_traffic_bytes": usage["traffic"] or 0,
    })


@api_view(["GET", "POST"])
@transaction.atomic
def projects(request):
    if request.method == "POST":
        created = service.create_project(
            request.user,
            request.data.get("name", ""),
            request.data.get("slug") or None,
            request.data.get("description", ""),
            private=request.data.get("private", False),
        )
        if request.data.get("starter") == "puffin":
            from .starter import seed_puffin

            game, membership = service.get_project(request.user, created["slug"])
            seed_puffin(request.user, game)
            created.update(service.project_summary(game, membership))
        return Response(created, status=201)
    return Response(service.list_projects(request.user))


@api_view(["GET", "PATCH", "DELETE"])
@transaction.atomic
def project(request, slug):
    if request.method == "DELETE":
        service.delete_project(request.user, slug)
        return Response(status=204)
    if request.method == "PATCH":
        service.update_project_settings(request.user, slug, request.data)
    return Response(service.project_detail(request.user, slug))


@api_view(["GET"])
def source(request, slug):
    return Response(service.browse_source(request.user, slug, request.GET.get("path", "")))


@api_view(["GET"])
def changes(request, slug):
    """The files a proposal, a checkpoint or the caller's own draft changes, with a diff of each."""
    if request.GET.get("proposal"):
        try:
            proposal_id = int(request.GET["proposal"])
        except ValueError:
            raise WorkspaceError("That is not a proposal.") from None
        return Response(service.proposal_changes(request.user, slug, proposal_id, request.GET.get("revision"), request.GET.get("since")))
    if request.GET.get("checkpoint"):
        return Response(service.checkpoint_changes(request.user, slug, request.GET["checkpoint"]))
    return Response(service.draft_changes(request.user, slug))


@api_view(["POST"])
def fork(request, slug):
    return Response(service.fork_project(request.user, slug, request.data.get("name")), status=201)


@api_view(["POST"])
def publish(request, slug):
    service.publish_version(
        request.user, slug, request.data.get("checkpoint") or None, listed=request.data.get("listed")
    )
    return Response(service.project_detail(request.user, slug))


@api_view(["POST"])
def unpublish(request, slug):
    service.unpublish(request.user, slug)
    return Response(service.project_detail(request.user, slug))


@api_view(["POST"])
def accept_proposal(request, slug, proposal_id):
    result = service.accept_proposal(request.user, slug, proposal_id, request.data.get("revision"))
    if result.get("stale"):
        return Response({**result, "error": "This proposal changed. Review the new revision before accepting."}, status=409)
    if not result["accepted"]:
        paths = ", ".join(f["path"] for f in result["conflicts"]["files"])
        raise WorkspaceError(
            f"This proposal conflicts with the game in {paths}. Ask your agent to accept proposal "
            f"{proposal_id}; it will be shown the conflicting files and can settle them with you."
        )
    return Response(service.project_detail(request.user, slug))


@api_view(["POST"])
def decline_proposal(request, slug, proposal_id):
    service.decline_proposal(request.user, slug, proposal_id)
    return Response(service.project_detail(request.user, slug))


@api_view(["POST"])
def invites(request, slug):
    service.create_project_invite(request.user, slug, request.data.get("role"))
    return Response(service.project_detail(request.user, slug), status=201)


@api_view(["DELETE"])
def invite_delete(request, slug, code):
    found, membership = service.get_project(request.user, slug)
    service.require(membership, "can_manage", "withdraw invites")
    found.invites.filter(code=code, used_at__isnull=True).delete()
    return Response(service.project_detail(request.user, slug))


def open_invite(code, lock=False):
    invites = Invite.objects.select_related("project", "created_by")
    if lock:
        # Membership changes and invite redemption take the project lock first.
        project_id = Invite.objects.filter(code=code).values_list("project_id", flat=True).first()
        Project.objects.select_for_update(no_key=True).filter(pk=project_id).first()
        invites = invites.select_for_update(of=("self",))
    invite = invites.filter(code=code, used_at__isnull=True).first()
    if invite is None:
        raise WorkspaceError("This invite has been used or withdrawn. Ask for a new one.")
    issuer = invite.project.membership_for(invite.created_by)
    if issuer is None or not issuer.can_manage:
        raise WorkspaceError("This invite was withdrawn. Ask a current owner for a new one.")
    service.require(issuer, "can_manage", "invite people")
    return invite


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def invite(request, code):
    if request.method == "GET":
        if request.user.is_authenticated:
            joined = Invite.objects.filter(code=code, used_by=request.user).values_list("project__slug", flat=True).first()
            if joined:
                return Response({"joined": joined})
        found = open_invite(code)
        return Response(
            {
                "game": found.project.name,
                "slug": found.project.slug,
                "role": found.role,
                "invited_by": found.created_by.username,
            }
        )
    if not request.user.is_authenticated:
        raise WorkspaceError("Sign in to accept this invite.")
    with transaction.atomic():
        found = open_invite(code, lock=True)
        join_invite(found, request.user)
    return Response({"slug": found.project.slug})


def join_invite(invite, user):
    Membership.objects.get_or_create(project=invite.project, user=user, defaults={"role": invite.role})
    invite.used_by, invite.used_at = user, timezone.now()
    invite.save(update_fields=["used_by", "used_at"])


@api_view(["PATCH", "DELETE"])
@transaction.atomic
def member(request, slug, user_id):
    found, membership = service.get_project(request.user, slug, lock=True)
    if not (request.method == "DELETE" and user_id == request.user.pk):
        service.require(membership, "can_manage", "manage people")
    target = found.memberships.filter(user_id=user_id).first()
    if target is None:
        raise WorkspaceError("That person is not on this game.")
    other_owners = found.memberships.filter(role=Role.OWNER).exclude(pk=target.pk).exists()
    if request.method == "DELETE":
        if target.role == Role.OWNER and not other_owners:
            raise WorkspaceError("A game needs at least one owner.")
        target.delete()
        if user_id == request.user.pk:
            return Response(status=204)
    else:
        role = request.data.get("role", target.role)
        if role not in Role.values:
            raise WorkspaceError("That is not a role.")
        if target.role == Role.OWNER and role != Role.OWNER and not other_owners:
            raise WorkspaceError("A game needs at least one owner.")
        if target.role == Role.PLAYER and role != Role.PLAYER and target.user_id != found.created_by_id:
            from .publishing import check_collaborator_space
            check_collaborator_space(found)
        if target.role != role:
            target.can_accept_proposals = False
        target.role = role
        if role == Role.EDITOR and "can_accept_proposals" in request.data:
            target.can_accept_proposals = bool(request.data["can_accept_proposals"])
        target.save()
    return Response(service.project_detail(request.user, slug))


@api_view(["GET"])
@permission_classes([AllowAny])
def arcade(request, slug=None):
    from .playtest import note_ticket, playable_project
    revision = request.GET.get("revision", "") if slug else ""
    if slug:
        game = playable_project(request, slug)
        if not revision and not game.published_sha:
            return Response({"error": "This game has no published release. Open its revision link."}, status=404)
        if revision:
            if len(revision) < 12:
                return Response({"error": "Open the complete revision link."}, status=404)
            revision = service.resolve_checkpoint(game, revision)
        games = Project.objects.filter(pk=game.pk)
    else:
        games = Project.objects.filter(private=False, listed=True, suspended=False).exclude(published_sha="")
    games = games.annotate(plays=Count("public_plays")).select_related("created_by").order_by("-published_at", "slug")
    if not settings.GAMES_BASE_DOMAIN:
        games = games.filter(slug=settings.SINGLE_GAME_SLUG)
    owners = {}
    for member in Membership.objects.filter(project__in=games.values("pk"), role=Role.OWNER).select_related("user").order_by("user__username"):
        owners.setdefault(member.project_id, []).append(member.user.username)
    cards = [{
        "slug": g.slug,
        "name": g.name,
        "description": g.description,
        "url": published_url(g),
        "published_at": int(g.published_at.timestamp()) if g.published_at else None,
        "allow_forks": g.allow_forks,
        "fork_credit": g.fork_credit,
        "made_by": list(dict.fromkeys([g.created_by.username, *owners.get(g.pk, [])])),
        "plays": g.plays,
        "player_mode": g.player_mode,
        "max_players": g.max_players,
        "how_to_play": g.how_to_play,
        "cover_url": published_url(g) + quote(g.cover_path) if g.cover_path else None,
        **({"about": g.about} if slug else {}),
    } for g in games]
    if slug:
        if not cards:
            return Response({"error": "This game page is unavailable."}, status=404)
        sha = revision or game.published_sha
        pin = checkpoint_url(game, sha)
        latest = published_url(game) if game.published_sha else None
        play = pin if revision else latest + "?release=" + sha
        # Players see which outside services this revision was approved to contact, and why.
        from serving.models import BuildReview
        approved = BuildReview.objects.filter(project=game, revision=sha, origins_approved=True).exclude(origins=[]).first()
        services = {"origins": approved.origins, "purpose": approved.origin_purpose} if approved else None
        return Response({**cards[0], "private": game.private, "url": play, "pinned_url": pin, "latest_url": latest,
                         "services": services,
                         "revision": sha, "is_checkpoint": bool(revision), "feedback_enabled": game.feedback_enabled,
                         "ticket": note_ticket(game, sha)})
    return Response(cards)


@api_view(["POST"])
def assets(request, slug):
    """Register a file chosen on the game's page; the browser then sends its bytes to the link."""
    upload = service.create_asset_upload(
        request.user, slug, request.data.get("filename"), request.data.get("size"), request.data.get("content_type", "")
    )
    return Response(upload, status=201)


@api_view(["DELETE"])
def asset(request, slug, asset_id):
    service.delete_asset(request.user, slug, asset_id)
    return Response(service.project_detail(request.user, slug))


@csrf_exempt
def asset_upload(request, token):
    """Receives an asset's bytes in development, where there is no R2 bucket.

    The signed token in the address is the permission, so there is no login
    or CSRF check: an agent calls this with curl.
    """
    from . import assets as storage
    from .models import Asset

    asset = Asset.objects.filter(pk=storage.read_upload_token(token), withdrawn=False).first()
    if request.method != "PUT" or asset is None or storage.uses_r2():
        return JsonResponse({"error": "This upload link is not valid. Ask for a new one."}, status=404)
    body = request.read(asset.size + 1)
    if len(body) != asset.size:
        return JsonResponse({"error": f"Expected exactly {asset.size} bytes."}, status=400)
    path = storage.local_path(asset)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    return JsonResponse({"path": asset.path})
