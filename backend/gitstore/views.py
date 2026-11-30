"""git push and git clone over HTTPS.

Dulwich speaks the smart HTTP protocol; this view authenticates the caller,
decides which refs they may move, and hands Dulwich a repository whose
objects and refs are in Postgres.
"""

import base64
import io
import zlib

from django.db import transaction
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from dulwich.server import Backend
from dulwich.web import HTTPGitApplication

from accounts.models import AccessToken
from workspace import service, transfers
from workspace.service import WorkspaceError

from .store import ObjectTooLarge, PostgresRepo

MAX_PUSH_BYTES = 50 * 1024 * 1024
# Git history lives in Postgres, which is the wrong place for large binaries.
# Those go through asset uploads instead.
MAX_OBJECT_BYTES = 5 * 1024 * 1024
REALM = 'Basic realm="Git", charset="UTF-8"'


class _OneRepo(Backend):
    def __init__(self, repo):
        self.repo = repo

    def open_repository(self, path):
        return self.repo


def _basic_password(request):
    scheme, _, encoded = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "basic":
        return None
    try:
        _username, _, password = base64.b64decode(encoded).decode().partition(":")
    except ValueError:
        return None
    return password


def _plain(status, text, **headers):
    return HttpResponse(text + "\n", status=status, content_type="text/plain", headers=headers)


@csrf_exempt
def git_http(request, slug, rest):
    password = _basic_password(request)
    send = transfers.authenticate(password, slug) if password and not password.startswith("mgn_") else None
    user = send.user if send else AccessToken.authenticate(password)
    if user is None:
        return _plain(401, "Use an access token as the password.", **{"WWW-Authenticate": REALM})
    try:
        project, membership = service.get_project(user, slug)
    except WorkspaceError as exc:
        return _plain(404, str(exc))
    if not membership.can_see_source:
        return _plain(403, "Your role on this game cannot read its source.")

    if rest not in ("info/refs", "git-upload-pack", "git-receive-pack"):
        return _plain(404, "Not a Git address.")
    writing = rest == "git-receive-pack" or request.GET.get("service") == "git-receive-pack"
    if writing and not membership.can_edit:
        return _plain(403, "Your role on this game cannot push to it.")

    body = request.read(MAX_PUSH_BYTES + 1)
    if len(body) > MAX_PUSH_BYTES:
        return _plain(413, "That push is too large.")
    if request.headers.get("Content-Encoding") == "gzip":
        # Inflate with a cap, so a small request cannot expand into a huge one.
        inflater = zlib.decompressobj(16 + zlib.MAX_WBITS)
        try:
            body = inflater.decompress(body, MAX_PUSH_BYTES + 1)
        except zlib.error:
            return _plain(400, "That request body is not valid gzip.")
        if len(body) > MAX_PUSH_BYTES or inflater.unconsumed_tail:
            return _plain(413, "That push is too large.")

    environ = {
        "REQUEST_METHOD": request.method,
        "PATH_INFO": f"/repo/{rest}",
        "QUERY_STRING": request.META.get("QUERY_STRING", ""),
        "CONTENT_TYPE": request.content_type or "",
        "CONTENT_LENGTH": str(len(body)),
        "wsgi.input": io.BytesIO(body),
    }
    response = {}
    written = []

    # Dulwich sends most of its output through the write callable that
    # start_response returns, and only some of it by yielding.
    def start_response(status, headers, exc_info=None):
        response["status"] = int(status.split(" ")[0])
        response["headers"] = headers
        return written.append

    try:
        content = _run_git(project, membership, writing, environ, start_response, written, send)
    except WorkspaceError as exc:
        return _plain(403, str(exc))
    except ObjectTooLarge as exc:
        # Raised out of the transaction, so nothing from this push is kept.
        return _plain(413, f"Push refused: {exc}.")

    reply = HttpResponse(content, status=response["status"])
    for name, value in response["headers"]:
        reply[name] = value
    return reply


def _run_git(project, membership, writing, environ, start_response, written, send):
    with transaction.atomic():
        if writing:
            service._lock(project)
            project.refresh_from_db(fields=["suspended"])
            membership = project.membership_for(membership.user)
            if membership is None or not membership.can_edit:
                raise WorkspaceError("You no longer have permission to push to this game.")
            service.require(membership, "can_edit", "push")
            if environ["REQUEST_METHOD"] == "POST":
                from projects.publishing import consume
                from django.conf import settings
                consume(project.created_by_id, "uploads", settings.PUBLISHER_DAILY_UPLOADS)
            if send:
                send.refresh_from_db()
        allow = transfers.push_rule(send, project, membership) if send else service.push_rule(project, membership)
        repo = PostgresRepo(
            project.id, allow=allow, max_object_bytes=MAX_OBJECT_BYTES
        )
        yielded = b"".join(HTTPGitApplication(_OneRepo(repo))(environ, start_response))
        service.after_push(project, membership, repo.refs.updated)
        if send and send.ref.encode() in repo.refs.updated:
            transfers.record(send, project, membership, repo.refs.updated[send.ref.encode()].decode())
    return b"".join(written) + yielded
