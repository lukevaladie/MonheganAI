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
    if settings.VERIFY_PUBLISHERS and (not user.email or user.verified_email != user.email or user.terms_version != TERMS_VERSION):
        raise WorkspaceError("Verify your publisher email in Account before sharing a game.")


def lock_owner(owner_id):
    return User.objects.select_for_update().get(pk=owner_id)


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


def check_storage(owner_id, additional=0):
    from gitstore.models import GitObject
    from .models import Asset
    from serving.models import SealedAsset
    from workspace.service import WorkspaceError
    lock_owner(owner_id)
    assets = Asset.objects.filter(project__created_by_id=owner_id).aggregate(size=Sum("size"))["size"] or 0
    objects = GitObject.objects.filter(project__created_by_id=owner_id).aggregate(
        size=Sum(Length("data"), output_field=IntegerField()))["size"] or 0
    sealed = SealedAsset.objects.filter(asset__project__created_by_id=owner_id).aggregate(size=Sum("asset__size"))["size"] or 0
    if assets + sealed + objects + additional > settings.PUBLISHER_STORAGE_BYTES:
        raise WorkspaceError("Publisher storage is full. Remove unused projects or contact the operator.")
