"""MCP arranges a transfer. Git moves the files and records the receipt atomically."""
import secrets
from uuid import UUID

from django.core import signing
from django.db import connection, transaction

from gitstore.store import PostgresObjectStore
from serving.addresses import checkpoint_url
from . import service
from .models import GameTransfer

SALT = "monhegan.git-transfer"
LIFETIME = 900


def _id(value):
    try:
        return UUID(str(value))
    except ValueError:
        raise service.WorkspaceError("Generate a UUID for this send and reuse it on retries.") from None


@transaction.atomic
def prepare(user, request_id, project="", new_name="", title="Local game update", private=False):
    key = _id(request_id)
    project, new_name = project.strip(), new_name.strip()[:80]
    if bool(project) == bool(new_name):
        raise service.WorkspaceError("Choose an existing game or give the new game a name.")
    # Serialize retries of this send without locking the account ahead of the project.
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", [f"transfer:{user.pk}:{key}"])
    send = GameTransfer.objects.filter(user=user, request_id=key).select_related("project").first()
    if send:
        if new_name != send.new_name or (project and project != send.project.slug):
            raise service.WorkspaceError("This send belongs to a different game. Start a new send.")
        game, member = service.get_project(user, send.project.slug, lock=True)
        send.refresh_from_db()
    else:
        slug = project or service.create_project(user, new_name, private=private)["slug"]
        game, member = service.get_project(user, slug, lock=True)
        service.require(member, "can_edit", "send a version")
        ref = service.MAIN if member.can_manage else service.person_ref(user)
        previous = service.read_ref(game, ref)
        send = GameTransfer.objects.create(
            user=user, project=game, request_id=key, new_name=new_name, ref=ref, previous=previous,
            base=previous or service.read_ref(game, service.MAIN), title=title.strip()[:120] or "Local game update",
        )
    service.require(member, "can_edit", "send a version")
    if private and not game.private:
        raise service.WorkspaceError("This project currently has public play links. Its owner can make it private in Settings.")
    if send.receipt:
        return send.receipt
    current = service.read_ref(game, send.ref)
    if current != send.previous or (not current and service.read_ref(game, service.MAIN) != send.base):
        raise service.WorkspaceError("Another version arrived. Compare it with your local changes and start a new send.")
    return {"project": game.slug, "request_id": str(key), "git_url": service.git_url(game), "ref": send.ref,
            "base": send.base, "git_username": "transfer", "git_password": signing.dumps([send.pk, user.session_generation], salt=SALT),
            "expires_in_seconds": LIFETIME}


def authenticate(password, slug):
    try:
        pk, generation = signing.loads(password, salt=SALT, max_age=LIFETIME)
    except (signing.BadSignature, TypeError, ValueError):
        return None
    return GameTransfer.objects.select_related("user").filter(pk=pk, project__slug=slug, user__is_active=True,
        user__session_generation=generation).first()


def push_rule(send, game, member):
    store = PostgresObjectStore(game.pk)

    def allow(name, old, new):
        if (name.decode() != send.ref or not new or send.receipt or not member.can_edit
                or (send.ref == service.MAIN) != member.can_manage):
            return False
        if (old or b"").decode() != send.previous or (not old and service.read_ref(game, service.MAIN) != send.base):
            raise PermissionError("Another version arrived. Fetch it, compare the changed files and start a new send.")
        sha = new.decode()
        if send.base and not service._extends(store, sha, send.base):
            raise PermissionError("Start from the supplied game version and reapply your changes before sending.")
        return True
    return allow


def record(send, game, member, revision):
    """Called after this transfer's Git update, inside the same transaction."""
    url = checkpoint_url(game, revision)
    receipt = {"project": game.slug, "request_id": str(send.request_id), "revision": revision, "url": url,
               "room_url": url + "?room=" + secrets.token_hex(8)}
    if not member.can_manage and revision != service.read_ref(game, service.MAIN):
        receipt["proposal"] = service.offer_revision(game, member.user, revision, send.title)
    receipt["info_url"] = f"{service.settings.PLATFORM_ORIGIN}/arcade/{game.slug}?revision={revision}"
    from serving.jobs import queue_revision
    queue_revision(game, revision)
    send.revision, send.receipt = revision, receipt
    send.save(update_fields=["revision", "receipt"])
    return receipt


@transaction.atomic
def finish(user, project, request_id, revision):
    game, member = service.get_project(user, project, lock=True)
    service.require(member, "can_edit", "send a version")
    send = GameTransfer.objects.filter(user=user, project=game, request_id=_id(request_id)).first()
    if send and send.revision and send.revision == revision:
        return send.receipt
    # Git sends no update if the target already points at the desired commit.
    if (send and not send.revision and revision and send.previous == revision == service.read_ref(game, send.ref)
            and (send.ref == service.MAIN) == member.can_manage):
        return record(send, game, member, revision)
    raise service.WorkspaceError("This send has no receipt for that revision. Check the push result and retry the same send.")
