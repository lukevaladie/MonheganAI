"""Serves a game's files on the games domain.

The host name says which game and which version; see serving.addresses.
Private requests pass through serving.access before reaching these views.
"""

import mimetypes
from html import escape
from django.conf import settings

from django.http import Http404, HttpResponse, HttpResponseNotModified
from django.views.decorators.csrf import csrf_exempt
from dulwich.errors import NotTreeError
from dulwich.object_store import tree_lookup_path
from dulwich.objects import Blob, Commit

from gitstore.models import GitObject
from gitstore.store import PostgresObjectStore
from projects.models import Project
from workspace.models import Draft

from .addresses import SHORT_SHA, parse_host

CONTENT_TYPES = {
    ".js": "text/javascript",
    ".mjs": "text/javascript",
    ".json": "application/json",
    ".wasm": "application/wasm",
    ".glb": "model/gltf-binary",
    ".gltf": "model/gltf+json",
    ".webmanifest": "application/manifest+json",
}
VERSION_PATH = "_platform/draft-version"
LOG_PATH = "_platform/draft-log"
REVALIDATE = "no-cache"
MAX_LOG_ENTRIES = 40

# Added to the top of a draft's pages. It reports page loads and errors back,
# so the agent that wrote the code can find out what happened when it ran, and
# it reloads the page when the draft changes.
DRAFT_SCRIPT = """<script>(()=>{const v="%s";
const say=(kind,text)=>{try{navigator.sendBeacon("/_platform/draft-log",JSON.stringify({v,kind,text:String(text).slice(0,600)}))}catch{}};
addEventListener("error",e=>{const t=e.target;if(t&&t!==window&&(t.src||t.href))say("error","Failed to load "+(t.src||t.href));else say("error",e.message+(e.filename?" ("+e.filename.replace(location.origin,"")+":"+e.lineno+")":""))},true);
addEventListener("unhandledrejection",e=>say("error","Unhandled promise rejection: "+(e.reason&&e.reason.message||e.reason)));
const err=console.error;console.error=(...a)=>{say("console.error",a.map(String).join(" "));err.apply(console,a)};
addEventListener("load",()=>say("load",""));
setInterval(async()=>{try{const r=await fetch("/_platform/draft-version",{cache:"no-store"});const t=await r.text();if(r.ok&&t!==v)location.reload()}catch{}},2000)})()</script>"""


def _with_script(body, script):
    """Insert platform instrumentation without rewriting the game's stored files."""
    lowered = body[:2000].lower()
    for tag in (b"<head", b"<html", b"<!doctype"):
        at = lowered.find(tag)
        if at >= 0:
            end = body.find(b">", at) + 1
            return body[:end] + script + body[end:]
    return script + body


def healthz(request):
    return HttpResponse("ok", content_type="text/plain")


def build_identity(request):
    from django.http import JsonResponse
    review = request.game_review
    return JsonResponse({"slug": parse_host(request.get_host()).slug, "revision": review.revision},
                        headers={"Cache-Control": "no-store"})


def _resolve(target, project=None):
    """Return (project, tree sha, cache policy, is draft) for a Target."""
    project = project or Project.objects.filter(slug=target.slug).first()
    if project is None:
        raise Http404("There is no game at this address.")
    store = PostgresObjectStore(project.id)
    if target.kind == "published":
        if not project.published_sha:
            raise Http404("This game has not been published.")
        return store, store[project.published_sha.encode()].tree, "no-cache", False, project.published_sha
    if target.kind == "draft":
        draft = Draft.objects.filter(project=project, preview_key=target.value).first()
        if draft is None:
            raise Http404("There is no draft at this address.")
        return store, draft.tree_sha.encode(), "no-store", True, draft.tree_sha
    if len(target.value) < SHORT_SHA or not all(c in "0123456789abcdef" for c in target.value):
        raise Http404("There is no checkpoint at this address.")
    matches = list(
        GitObject.objects.filter(project=project, type_num=Commit.type_num, sha__startswith=target.value)
        .values_list("sha", flat=True)
        [:2]
    )
    if len(matches) != 1:
        raise Http404("There is no checkpoint at this address.")
    return store, store[matches[0].encode()].tree, REVALIDATE, False, matches[0]


def _blob(store, tree, path):
    try:
        _mode, sha = tree_lookup_path(store.__getitem__, tree, path.encode())
        obj = store[sha]
    except (KeyError, NotTreeError):
        return None
    return obj if isinstance(obj, Blob) else None


def _content_type(path):
    dot = path.rfind(".")
    guessed = CONTENT_TYPES.get(path[dot:].lower()) if dot >= 0 else None
    guessed = guessed or mimetypes.guess_type(path)[0] or "application/octet-stream"
    if guessed.startswith("text/") or guessed in ("application/json", "image/svg+xml"):
        guessed += "; charset=utf-8"
    return guessed


@csrf_exempt
def _record_preview_event(request, target):
    """Keep the latest things a draft's page reported, for the draft's owner to read."""
    import json
    import time

    from django.db import transaction

    try:
        event = json.loads(request.body[:4000])
        kind, text, version = str(event["kind"])[:20], str(event.get("text", ""))[:600], str(event["v"])[:40]
    except (ValueError, KeyError, TypeError):
        return HttpResponse(status=400)
    with transaction.atomic():
        draft = Draft.objects.select_for_update().filter(project__slug=target.slug, preview_key=target.value).first()
        if draft is not None and request.method == "POST":
            entry = {"at": int(time.time()), "version": version, "kind": kind, "text": text}
            draft.preview_log = (draft.preview_log + [entry])[-MAX_LOG_ENTRIES:]
            Draft.objects.filter(pk=draft.pk).update(preview_log=draft.preview_log)
    return HttpResponse(status=204)


def serve_asset(request, asset_id, name):
    """Serve exactly the inspected bytes on this revision's isolated origin."""
    from io import BytesIO
    from django.http import FileResponse
    from projects.models import Asset
    from .review import asset_bytes

    review = request.game_review
    digest = review.assets.get(asset_id)
    asset = Asset.objects.filter(project_id=review.project_id, public_id=asset_id, name=name).first()
    if not digest or not asset:
        raise Http404("This asset is absent from this revision.")
    response = FileResponse(BytesIO(asset_bytes(asset, digest)), content_type=_content_type(name))
    response["Cache-Control"] = REVALIDATE
    return response


@csrf_exempt
def serve_game_file(request, path):
    # Git path lookup skips empty segments, so "server//rules.json" would reach the same file.
    # Compare the path the way the lookup reads it, and refuse spellings no build link uses.
    segments = [segment for segment in path.split("/") if segment]
    if "//" in path or path.startswith("/") or "." in segments or ".." in segments:
        raise Http404("There is no file at this address.")
    if segments == ["server", "rules.json"]:
        # Match rules run on the server and are never sent to players.
        raise Http404
    target = parse_host(request.get_host())
    if target is None:
        raise Http404("There is no game at this address.")
    store, tree, cache, is_draft, _revision = request.game_build

    if is_draft and path == VERSION_PATH:
        return HttpResponse(tree.decode(), content_type="text/plain", headers={"Cache-Control": "no-store"})
    if is_draft and path == LOG_PATH:
        return _record_preview_event(request, target)

    if not path or path.endswith("/"):
        path += "index.html"
    blob = _blob(store, tree, path)
    if blob is None:
        nested = path + "/index.html"
        blob = _blob(store, tree, nested)
        if blob is not None:
            path = nested
    if blob is None:
        if is_draft and path == "index.html":
            body = (
                b"<!doctype html><title>Empty draft</title>"
                b'<body style="margin:0;height:100vh;display:grid;place-items:center;background:#09090b;'
                b'color:#a1a1aa;font:15px system-ui,sans-serif">'
                b"<p>Nothing here yet. Ask your agent to start the game.</p>"
            )
            return HttpResponse(_with_script(body, (DRAFT_SCRIPT % tree.decode()).encode()), status=404, headers={"Cache-Control": "no-store"})
        raise Http404("There is no file at this address.")

    content_type = _content_type(path)
    match_version = request.game_review.revision if content_type.startswith("text/html") else ""
    track_play = target.kind == "published" and content_type.startswith("text/html") and not hasattr(request, "play_user_id")
    # The public HTML representation includes instrumentation even when the blob itself hasn't changed.
    variant = f"-play-v1-{store.project_id}" if track_play else ""
    if match_version:
        variant += "-match-report-v1-" + match_version
    etag = f'"{blob.id.decode()}{variant}"'
    if not is_draft and request.headers.get("If-None-Match") == etag:
        return HttpResponseNotModified(headers={"ETag": etag, "Cache-Control": cache})

    body = blob.data
    if match_version:
        body = _with_script(body, f'<meta name="monhegan-revision" content="{match_version}">'.encode())
    if is_draft and content_type.startswith("text/html"):
        body = _with_script(body, (DRAFT_SCRIPT % tree.decode()).encode())
    elif track_play:
        script = f'<script defer src="/_platform/play.js" data-game="{store.project_id}"></script>'
        body = _with_script(body, script.encode())

    if match_version and not is_draft:
        report = escape(f"{settings.PLATFORM_ORIGIN}/arcade/{target.slug}?revision={match_version}#report", quote=True)
        body += (f'<a href="{report}" aria-label="Report this game to MonheganAI" '
                 'style="position:fixed;right:4px;bottom:4px;z-index:2147483647;background:#202331;'
                 'color:white;padding:3px 6px;font:12px system-ui;border-radius:3px">Report game</a>').encode()
    response = HttpResponse(body, content_type=content_type)
    response["Cache-Control"] = cache
    response["X-Content-Type-Options"] = "nosniff"
    if not is_draft:
        response["ETag"] = etag
    return response
