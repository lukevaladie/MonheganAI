"""URL configuration for the platform service."""

from urllib.parse import urlencode, urlsplit

from django.conf import settings
from django.contrib import admin
from django.http import HttpResponse, HttpResponseRedirect
from django.urls import path, re_path

from accounts import api as accounts_api
from arcade import operations
from accounts.verification import verify_email
from gitstore.views import git_http
from serving.access import authorize
from serving.notify import wake
from serving.addresses import _origin
from projects import api as projects_api
from projects import exports, html_upload, playtest, source_handoff


def healthz(request):
    return HttpResponse("ok", content_type="text/plain")


def waiting_for_game_host(request, label):
    headers = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
    if settings.GAMES_BASE_DOMAIN or label == settings.SINGLE_GAME_SLUG:
        room = request.GET.get("room")
        return HttpResponseRedirect(_origin(label) + ("?" + urlencode({"room": room}) if room else ""), headers=headers)
    return HttpResponse("This game link is reserved. It will open when the arcade connects its wildcard games domain.",
                        status=503, content_type="text/plain", headers=headers)


def security_txt(request):
    """Where to report a vulnerability, in the form scanners and researchers look for."""
    if not settings.OPERATOR_EMAIL:
        return HttpResponse("The operator of this installation has not published a security contact.\n",
                            status=404, content_type="text/plain")
    from datetime import timedelta

    from django.utils import timezone
    expires = (timezone.now() + timedelta(days=180)).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines = [f"Contact: mailto:{settings.OPERATOR_EMAIL}", f"Expires: {expires}",
             f"Canonical: {settings.PLATFORM_ORIGIN}/.well-known/security.txt", "Preferred-Languages: en"]
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain; charset=utf-8")


def frontend(request):
    """Every other address belongs to the React app, which does its own routing."""
    alias = settings.RENDER_EXTERNAL_HOSTNAME
    if alias and alias != urlsplit(settings.PLATFORM_ORIGIN).hostname and request.get_host() == alias:
        return HttpResponseRedirect(settings.PLATFORM_ORIGIN + request.get_full_path())
    index = settings.FRONTEND_DIST / "index.html"
    if not index.is_file():
        return HttpResponse(
            "The front end has not been built. Run `npm run build` in frontend/, "
            "or use `npm run dev` and open the address it prints.\n",
            content_type="text/plain",
            status=503,
        )
    return HttpResponse(index.read_bytes(), content_type="text/html", headers={"Cache-Control": "no-cache"})


api = [
    path("operator/overview", operations.overview),
    path("operator/users", operations.users),
    path("operator/users/<int:pk>", operations.account),
    path("operator/games", operations.games),
    path("operator/games/<slug:slug>", operations.game),
    path("operator/reports", operations.reports),
    path("operator/reports/<int:pk>", operations.report),
    path("operator/reviews", operations.reviews),
    path("operator/reviews/<int:pk>", operations.review_action),
    path("me", accounts_api.me),
    path("report-target", playtest.report_target),
    path("publisher/verify", verify_email),
    path("signup", accounts_api.signup),
    path("login", accounts_api.sign_in),
    path("logout", accounts_api.sign_out),
    path("password/reset", accounts_api.request_reset),
    path("password/reset/confirm", accounts_api.confirm_reset),
    path("password", accounts_api.change_password),
    path("account/email", accounts_api.change_email),
    path("account/limits", projects_api.creator_limits),
    path("account/close", accounts_api.close_account),
    path("agents", accounts_api.agents),
    path("agents/<int:grant_id>", accounts_api.agent),
    path("agent-requests/<str:key>", accounts_api.agent_request),
    path("tokens", accounts_api.tokens),
    path("tokens/<int:token_id>", accounts_api.token),
    path("arcade", projects_api.arcade),
    path("arcade/<slug:slug>", projects_api.arcade),
    path("arcade/<slug:slug>/notes", playtest.submit),
    path("html-upload", html_upload.upload_html),
    path("projects/<slug:slug>/feedback", playtest.feedback),
    path("projects/<slug:slug>/export/<slug:revision>", exports.download),
    path("projects/<slug:slug>/handoff-download/<slug:revision>", exports.download_handoff),
    path("projects/<slug:slug>/desktop/<slug:revision>", exports.download_desktop),
    path("projects/<slug:slug>/inspections/<slug:revision>", playtest.scan_status),
    path("invites/<str:code>", projects_api.invite),
    path("projects", projects_api.projects),
    path("projects/<str:slug>", projects_api.project),
    path("projects/<str:slug>/changes", projects_api.changes),
    path("projects/<str:slug>/handoff/<slug:revision>", source_handoff.checkpoint_source),
    path("projects/<str:slug>/source", projects_api.source),
    path("projects/<str:slug>/fork", projects_api.fork),
    path("projects/<str:slug>/publish", projects_api.publish),
    path("projects/<str:slug>/unpublish", projects_api.unpublish),
    path("projects/<str:slug>/proposals/<int:proposal_id>/accept", projects_api.accept_proposal),
    path("projects/<str:slug>/proposals/<int:proposal_id>/decline", projects_api.decline_proposal),
    path("projects/<str:slug>/assets", projects_api.assets),
    path("projects/<str:slug>/assets/<str:asset_id>", projects_api.asset),
    path("projects/<str:slug>/invites", projects_api.invites),
    path("projects/<str:slug>/invites/<str:code>", projects_api.invite_delete),
    path("projects/<str:slug>/members/<int:user_id>", projects_api.member),
]

urlpatterns = [
    re_path(r"^waiting-for-game-host/(?P<label>[a-z0-9][a-z0-9-]{0,62})/$", waiting_for_game_host),
    path("play-authorize", authorize),
    path("healthz", healthz),
    path(".well-known/security.txt", security_txt),
    path("api/inspection-wake", wake),
    path("admin/", admin.site.urls),
    *[path(f"api/{route.pattern}", route.callback) for route in api],
    path("api/asset-uploads/<str:token>", projects_api.asset_upload),
    re_path(r"^git/(?P<slug>[a-z0-9-]+)\.git/(?P<rest>.+)$", git_http),
    re_path(r"^(?!api/|git/|admin/|static/|mcp).*$", frontend),
]
