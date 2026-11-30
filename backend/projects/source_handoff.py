"""Private provenance for rebuilding an immutable browser checkpoint."""
import re
from urllib.parse import urlsplit

from django.core.validators import URLValidator
from django.db import transaction
from rest_framework.decorators import api_view
from rest_framework.response import Response

from workspace import service
from .models import SourceReference

FIELDS = ("repository", "commit", "instructions")


def handoff(user, slug, revision, data=None):
    game, member = service.get_project(user, slug)
    service.require(member, "can_see_source", "see editable source")
    sha = service.resolve_checkpoint(game, revision)
    records = SourceReference.objects.filter(project=game, revision=sha)
    if data is None:
        return records.values(*FIELDS).first()
    service.require(member, "can_manage", "record editable source")
    repo, commit, instructions = (data.get(field) for field in FIELDS)
    if not all(isinstance(value, str) for value in (repo, commit, instructions)):
        raise service.WorkspaceError("Supply a repository URL, commit and build instructions.")
    URLValidator(schemes=["https"])(repo)
    url = urlsplit(repo)
    if url.username or url.password or url.query or url.fragment or len(repo) > 500 or not url.path.strip("/"):
        raise service.WorkspaceError("Use a clean HTTPS repository URL without authentication or query parameters.")
    if not re.fullmatch(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})", commit):
        raise service.WorkspaceError("Supply the full Git commit hash of the editable source.")
    if not 0 < len(instructions.strip()) <= 4000 or "\x00" in instructions:
        raise service.WorkspaceError("Supply build instructions of 1 to 4,000 characters.")
    values = dict(repository=repo, commit=commit.lower(), instructions=instructions.strip())
    with transaction.atomic():
        record, _ = SourceReference.objects.get_or_create(project=game, revision=sha, defaults=values)
        if any(getattr(record, field) != value for field, value in values.items()):
            raise service.WorkspaceError("This checkpoint already has a source record. Record changes on a new checkpoint.")
    return values


@api_view(["GET", "POST"])
def checkpoint_source(request, slug, revision):
    return Response({"source": handoff(request.user, slug, revision, request.data if request.method == "POST" else None)})
