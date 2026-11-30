"""Package one inspected game checkpoint with the software needed to host it."""
import json
import stat
import tempfile
from urllib.parse import urlencode
from zipfile import ZIP_DEFLATED, ZipFile

from asgiref.sync import sync_to_async
from django.conf import settings
from django.core import signing
from django.http import FileResponse, JsonResponse, StreamingHttpResponse
from dulwich.object_store import iter_tree_contents
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny

from accounts.models import User
from gitstore.store import PostgresObjectStore
from serving.checks import ScanIssue
from serving.jobs import ensure_review
from serving.review import asset_bytes
from workspace import service
from . import portable_files
from .project_handoff import project_archive
from .desktop import game_origin, windows_archive

ROOT = settings.BASE_DIR.parent
SALT = "owner-game-export-v1"


def selection(user, slug, revision):
    project, member = service.get_project(user, slug)
    service.require(member, "can_manage", "export this game", authoring=False)
    return project, service.resolve_checkpoint(project, revision or project.published_sha)


def download_details(user, slug, revision, *, desktop=False, online_origin="", handoff=False):
    project, sha = selection(user, slug, revision)
    origin = game_origin(online_origin) if desktop else ""
    kind = "handoff-download" if handoff else ("desktop" if desktop else "export")
    url = f"{settings.PLATFORM_ORIGIN}/api/projects/{project.slug}/{kind}/{sha}"
    if origin:
        url += "?" + urlencode({"service": origin})
    scope = [user.pk, user.session_generation, project.slug, sha] + ([origin] if desktop else [])
    token = signing.dumps(scope, salt=SALT + ("-handoff" if handoff else "-desktop" if desktop else ""))
    instructions = ("Extract the entire ZIP on 64-bit Windows and launch Game.exe." if desktop else
                    "Unzip the archive and follow HOSTING.md.")
    if handoff:
        instructions = "Keep this owner archive private. Extract the ZIP and follow README.md."
    return {"revision": sha, "url": url,
            "headers": {"X-Monhegan-Export": token}, "expires_in_seconds": 300,
            "instructions": "Download within five minutes using the private header. " + instructions}


def safe_path(name):
    try:
        return portable_files.safe_path(name)
    except ValueError as exc:
        raise service.WorkspaceError(str(exc)) from None


def archive(project, sha):
    store = PostgresObjectStore(project.pk)
    tree = store[sha.encode()].tree
    review = ensure_review(project, store, tree, sha)
    output = tempfile.TemporaryFile()
    paths = {}
    total = 0
    try:
        with ZipFile(output, "w", ZIP_DEFLATED, compresslevel=3) as z:
            def write(path, body):
                nonlocal total
                parts = safe_path(path)
                for i in range(1, len(parts) + 1):
                    original = "/".join(parts[:i])
                    key = original.casefold()
                    directory = i < len(parts)
                    if key in paths and (not directory or paths[key] != (original, True)):
                        raise service.WorkspaceError("Rename the files whose paths conflict at " + original)
                    paths[key] = (original, directory)
                total += len(body)
                if total > 256 * 1024 * 1024:
                    raise service.WorkspaceError("Split builds larger than 256 MiB before exporting them.")
                z.writestr(path, body)

            for item in iter_tree_contents(store, tree):
                try:
                    name = item.path.decode()
                except UnicodeError:
                    raise service.WorkspaceError("Use UTF-8 filenames before exporting.") from None
                parts = safe_path(name)
                if not stat.S_ISREG(item.mode) or parts[0].casefold() in {"_platform", "_assets"}:
                    raise service.WorkspaceError(f"Rename reserved paths and replace links in the build: {name}")
                write(name if name == "server/rules.json" else "public/" + name, store[item.sha].data)
            assets = {a.public_id: a for a in project.assets.filter(public_id__in=review.assets)}
            for asset_id, digest in review.assets.items():
                asset = assets.get(asset_id)
                if asset is None:
                    raise service.WorkspaceError("An inspected asset is missing. Restore it or export another checkpoint.")
                write(f"public/_assets/{asset_id}/{asset.name}", asset_bytes(asset, digest))
            from serving.versions import release
            version = release(review)
            portable_files.write_runtime(write, version.directory, version.sdk)
            manifest = {"version": 1, "slug": project.slug, "name": project.name, "revision": sha,
                        "creator": project.created_by.username, "attribution": project.fork_credit,
                        "private": project.private, "service_origins": review.origins,
                        "sdk_version": review.runtime_version, "protocol_version": version.protocol, "runtime_version": review.runtime_version,
                        "assets": review.assets}
            write("manifest.json", (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode())
        output.seek(0)
        return output
    except BaseException:
        output.close()
        raise


@api_view(["GET"])
@permission_classes([AllowAny])
def download(request, slug, revision):
    return serve_download(request, slug, revision, desktop=False)


@api_view(["GET"])
@permission_classes([AllowAny])
def download_desktop(request, slug, revision):
    return serve_download(request, slug, revision, desktop=True)


@api_view(["GET"])
@permission_classes([AllowAny])
def download_handoff(request, slug, revision):
    return serve_download(request, slug, revision, desktop=False, handoff=True)


def serve_download(request, slug, revision, *, desktop, handoff=False):
    user = request.user
    origin = game_origin(request.GET.get("service", "")) if desktop else ""
    grant = request.headers.get("X-Monhegan-Export")
    if grant:
        try:
            uid, generation, *scope = signing.loads(grant, salt=SALT + ("-handoff" if handoff else "-desktop" if desktop else ""), max_age=300)
            if scope != [slug, revision] + ([origin] if desktop else []):
                raise signing.BadSignature
            user = User.objects.get(pk=uid, is_active=True, session_generation=generation)
        except (User.DoesNotExist, signing.BadSignature, ValueError):
            return JsonResponse({"error": "Request a fresh export for this checkpoint."}, status=403)
    if not user.is_authenticated:
        return JsonResponse({"error": "Sign in as the game owner to download this checkpoint."}, status=403)
    project, sha = selection(user, slug, revision)
    try:
        stream = archive(project, sha)
        if desktop:
            with stream as source:
                stream = windows_archive(project, sha, source, origin)
        elif handoff:
            with stream as source:
                stream = project_archive(project, sha, source)
    except ScanIssue as issue:
        return JsonResponse({"error": str(issue), "status": issue.status},
                            status=403 if issue.status in {"flagged", "disabled"} else 503)
    except OSError:
        return JsonResponse({"error": "The host could not assemble the export. Check storage and the runtime installation."}, status=503)
    name = f"{project.slug}-{sha[:12]}{'-owner-handoff' if handoff else '-windows-x64' if desktop else ''}.zip"
    if hasattr(request, "scope"):
        async def chunks():
            try:
                while data := await sync_to_async(stream.read, thread_sensitive=False)(65536):
                    yield data
            finally:
                stream.close()
        response = StreamingHttpResponse(chunks(), content_type="application/zip")
        response["Content-Disposition"] = f'attachment; filename="{name}"'
    else:
        response = FileResponse(stream, as_attachment=True, filename=name)
    response["Cache-Control"] = "private, no-store"
    response["Content-Length"] = str(stream.seek(0, 2))
    stream.seek(0)
    return response
