"""Per-publisher limits shared by all authoring interfaces."""
from django.conf import settings
from django.db import transaction
from django.db.models import IntegerField, Sum
from django.db.models.functions import Length
from django.utils import timezone

from accounts.models import User


def require_publisher(user):
    from workspace.service import WorkspaceError
    if user.publishing_suspended or not user.is_active:
        raise WorkspaceError("Publishing is suspended for this account.")
    from accounts.verification import TERMS_VERSION
    if settings.VERIFY_PUBLISHERS and (user.pending_email or not user.email or user.verified_email != user.email or user.terms_version != TERMS_VERSION):
        raise WorkspaceError("Verify your publisher email in Account before sharing a game.")


def lock_owner(owner_id):
    return User.objects.select_for_update(no_key=True).get(pk=owner_id)


def consume(owner_id, field, limit):
    from .models import PublisherUsage
    from workspace.service import WorkspaceError
    with transaction.atomic():
        lock_owner(owner_id)
        usage, _ = PublisherUsage.objects.get_or_create(owner_id=owner_id, day=timezone.localdate())
        count = getattr(usage, field)
        if count >= limit:
            raise WorkspaceError("The publisher's daily " + field + " limit is reached. Try tomorrow.")
        setattr(usage, field, count + 1)
        usage.save(update_fields=[field])


def database_has_room():
    """Whether the shared database is below the share of its disk kept for uploads.

    Game files, history and saves all live in one database. When DATABASE_STORAGE_BYTES
    gives the size of its disk, new uploads stop at 80% so sign-in, play and moderation
    keep working while the operator makes room. The size is read at most once a minute.
    """
    limit = settings.DATABASE_STORAGE_BYTES
    if not limit:
        return True
    from django.core.cache import cache
    used = cache.get("database-bytes")
    if used is None:
        from django.db import connection
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_database_size(current_database())")
            used = cursor.fetchone()[0]
        cache.set("database-bytes", used, 60)
    return used < limit * 0.8


def check_storage(owner_id, additional=0):
    from gitstore.models import GitObject
    from .models import Asset
    from serving.models import SealedAsset
    from workspace.service import WorkspaceError
    if not database_has_room():
        raise WorkspaceError("The workshop's shared storage is nearly full. New uploads are paused until the operator adds room.")
    lock_owner(owner_id)
    assets = Asset.objects.filter(project__created_by_id=owner_id).aggregate(size=Sum("size"))["size"] or 0
    objects = GitObject.objects.filter(project__created_by_id=owner_id).aggregate(
        size=Sum(Length("data"), output_field=IntegerField()))["size"] or 0
    sealed = SealedAsset.objects.filter(asset__project__created_by_id=owner_id).aggregate(size=Sum("asset__size"))["size"] or 0
    if assets + sealed + objects + additional > settings.PUBLISHER_STORAGE_BYTES:
        raise WorkspaceError("Publisher storage is full. Remove unused projects or contact the operator.")
