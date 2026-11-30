"""Session-authenticated operations for the platform owner's in-app console."""
from django.contrib.admin.models import CHANGE, LogEntry
from django.core.paginator import InvalidPage, Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.cache import never_cache
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from accounts.models import User
from projects.models import PlaySession, Project, Role
from serving.addresses import published_url
from serving.models import BuildReview, PlayerNote
from serving.moderation import disable_review
from workspace.service import WorkspaceError
from .analytics import engagement


class PlatformAdmin(BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.platform_admin


def operator(methods):
    def decorate(view):
        return never_cache(api_view(methods)(permission_classes([PlatformAdmin])(view)))
    return decorate


def page(request, queryset, serialize):
    pager = Paginator(queryset, 25)
    try:
        result = pager.page(request.GET.get("page", 1))
    except InvalidPage:
        raise WorkspaceError("Choose a valid page.") from None
    return Response({"count": pager.count, "pages": pager.num_pages, "page": result.number,
                     "items": [serialize(row) for row in result]})


def search(request):
    return request.GET.get("q", "").strip()[:150]


def audit(request, obj, message):
    LogEntry.objects.log_actions(request.user.pk, [obj], CHANGE, message)


@operator(["GET"])
def overview(request):
    stats = engagement(request)
    activity = LogEntry.objects.select_related("user").order_by("-action_time", "-pk")[:8]
    return Response({**stats, "users": User.objects.exclude(username__startswith="closed.").count(),
                     "games": Project.objects.count(),
                     "open_reports": PlayerNote.objects.filter(kind="report", reviewed_at=None).count(),
                     "activity": [{"actor": row.user.username, "target": row.object_repr,
                                   "message": row.get_change_message(), "at": row.action_time} for row in activity]})


def account_row(user):
    return {"id": user.pk, "username": user.username, "email": user.email, "joined": user.date_joined,
            "last_login": user.last_login, "active": user.is_active, "restricted": user.publishing_suspended,
            "protected": user.is_staff or user.is_superuser, "closed": user.username.startswith("closed.")}


@operator(["GET"])
def users(request):
    q = search(request)
    rows = User.objects.filter(Q(username__icontains=q) | Q(email__icontains=q)).order_by("-date_joined", "-pk")
    return page(request, rows, account_row)


def revoke_access(user):
    user.session_generation += 1
    user.access_tokens.all().delete()
    user.oauth_grants.all().delete()
    PlaySession.objects.filter(membership__user=user).delete()


@operator(["GET", "POST"])
@transaction.atomic
def account(request, pk):
    qs = User.objects.select_for_update() if request.method == "POST" else User.objects
    user = get_object_or_404(qs, pk=pk)
    if request.method == "POST":
        if user.is_staff or user.is_superuser or user.username.startswith("closed."):
            raise WorkspaceError("This account is protected from console actions.")
        action = request.data.get("action")
        if action == "disable":
            user.is_active = False
            revoke_access(user)
        elif action == "enable":
            user.is_active = True
        elif action in ("restrict", "restore"):
            user.publishing_suspended = action == "restrict"
        elif action == "revoke":
            revoke_access(user)
        else:
            raise WorkspaceError("Unknown account action.")
        user.save(update_fields=["is_active", "session_generation", "publishing_suspended"])
        audit(request, user, {"enable": "Enabled account", "disable": "Disabled account and revoked access",
                             "restrict": "Paused publishing", "restore": "Restored publishing",
                             "revoke": "Revoked sessions and credentials"}[action])
    return Response({**account_row(user), "memberships": user.memberships.count(),
                     "tokens": user.access_tokens.count(), "agents": user.oauth_grants.values("client_id").distinct().count()})


def game_row(game):
    return {"slug": game.slug, "name": game.name, "creator": game.created_by.username,
            "created": game.created_at, "private": game.private, "listed": game.listed, "revision": game.published_sha,
            "suspended": game.suspended, "plays": game.plays}


@operator(["GET"])
def games(request):
    q = search(request)
    rows = Project.objects.select_related("created_by").filter(
        Q(name__icontains=q) | Q(slug__icontains=q) | Q(created_by__username__icontains=q))
    member = request.GET.get("member")
    if member:
        rows = rows.filter(memberships__user__username=member)
    return page(request, rows.annotate(plays=Count("public_plays")).order_by("name", "pk"), game_row)


@operator(["GET", "POST"])
@transaction.atomic
def game(request, slug):
    qs = Project.objects.select_related("created_by")
    if request.method == "POST":
        qs = qs.select_for_update(of=("self",))
    item = get_object_or_404(qs, slug=slug)
    if request.method == "POST":
        action = request.data.get("action")
        if request.data.get("revision") != item.published_sha:
            raise WorkspaceError("The published revision changed. Refresh this game before acting.")
        if action == "list":
            if item.private or item.suspended or not item.published_sha:
                raise WorkspaceError("Only published public games in good standing can be listed.")
            item.listed = True
        elif action == "unlist":
            item.listed = False
        elif action == "suspend":
            item.suspended, item.listed = True, False
        elif action == "resume":
            item.suspended = False
        elif action == "unpublish":
            item.published_sha, item.published_at, item.listed = "", None, False
        else:
            raise WorkspaceError("Unknown game action.")
        item.save(update_fields=["suspended", "listed", "published_sha", "published_at"])
        audit(request, item, {"list": "Listed game", "unlist": "Unlisted game", "suspend": "Suspended game",
                             "resume": "Restored game access", "unpublish": "Unpublished game"}[action])
    stats = engagement(request, item)
    item.plays = stats["all_plays"]
    return Response({**game_row(item), "description": item.description,
                     "owners": list(item.memberships.filter(role=Role.OWNER).values_list("user__username", flat=True)),
                     "live_url": published_url(item) if item.published_sha and not item.suspended else None,
                     "stats": stats})


def report_row(row):
    return {"id": row.pk, "slug": row.project.slug, "name": row.project.name, "revision": row.revision,
            "body": row.body, "created": row.created_at, "reviewed": row.reviewed_at}


@operator(["GET"])
def reports(request):
    rows = PlayerNote.objects.select_related("project").filter(kind="report")
    if request.GET.get("status") == "open":
        rows = rows.filter(reviewed_at=None)
    return page(request, rows.order_by("-created_at", "-pk"), report_row)


@operator(["GET", "POST"])
@transaction.atomic
def report(request, pk):
    qs = PlayerNote.objects.select_related("project")
    if request.method == "POST":
        qs = qs.select_for_update(of=("self",))
    note = get_object_or_404(qs, pk=pk, kind="report")
    if request.method == "POST":
        action = request.data.get("action")
        if action not in ("resolve", "reopen"):
            raise WorkspaceError("Unknown report action.")
        note.reviewed_at = timezone.now() if action == "resolve" else None
        note.save(update_fields=["reviewed_at"])
        audit(request, note, f"{'Resolved' if note.reviewed_at else 'Reopened'} report on {note.project.slug}")
    return Response(report_row(note))


def review_row(review):
    return {"id": review.pk, "slug": review.project.slug, "revision": review.revision, "status": review.status,
            "detail": review.detail, "disabled": review.disabled, "origins": review.origins,
            "purpose": review.origin_purpose, "approved": review.origins_approved, "checked": review.checked_at}


@operator(["GET"])
def reviews(request):
    rows = BuildReview.objects.select_related("project")
    if slug := request.GET.get("game"):
        rows = rows.filter(project__slug=slug)
    q = search(request)
    rows = rows.filter(Q(project__slug__icontains=q) | Q(revision__istartswith=q))
    return page(request, rows.order_by("-checked_at", "-pk"), review_row)


@operator(["POST"])
@transaction.atomic
def review_action(request, pk):
    review = get_object_or_404(BuildReview.objects.select_related("project"), pk=pk)
    action = request.data.get("action")
    if action == "recall":
        disable_review(review)
        audit(request, review, f"Recalled {review.project.slug} revision {review.revision[:12]}")
    elif action == "approve":
        # Approve only the exact origins and purpose the operator saw.
        changed = BuildReview.objects.filter(pk=pk, disabled=False, origin_purpose=request.data.get("purpose"),
            origins=request.data.get("origins")).exclude(origins=[]).exclude(origin_purpose="").update(origins_approved=True)
        if not changed:
            raise WorkspaceError("The external service request changed. Refresh the inspection before approving it.")
        audit(request, review, f"Approved external services for {review.project.slug} revision {review.revision[:12]}")
    else:
        raise WorkspaceError("Unknown inspection action.")
    return Response(status=204)
