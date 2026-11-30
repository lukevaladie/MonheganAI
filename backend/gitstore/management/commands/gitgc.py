"""Deletes Git objects nothing refers to any more.

Every edit to a draft writes a new file and new folders, and the versions it
replaced stay behind. An object is kept if it can be reached from a ref, a
draft, an open or accepted proposal, or the published version. Anything
newer than the grace period is kept too, so work in progress is never
collected.

    python manage.py gitgc            # report what would go
    python manage.py gitgc --delete   # remove it
"""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from dulwich.objects import Commit, Tree

from gitstore.models import GitObject, GitRef
from gitstore.store import EMPTY_TREE_SHA, PostgresObjectStore
from projects.models import Project
from workspace import service
from workspace.models import Draft, Proposal


def reachable(project):
    """Every object id that the project's refs, drafts, proposals and published version lead to."""
    store = PostgresObjectStore(project.id)
    store.load_commits()
    roots = set(GitRef.objects.filter(project=project).values_list("sha", flat=True))
    roots |= {project.published_sha, EMPTY_TREE_SHA}  # merges of a new game start from the empty tree
    roots.update(project.transfers.values_list("revision", flat=True))
    for proposal in Proposal.objects.filter(project=project):
        roots |= {proposal.head_sha, proposal.accepted_sha}
    for draft in Draft.objects.filter(project=project):
        roots |= {draft.base_sha, draft.merged_sha, draft.tree_sha}

    seen, queue = set(), [sha for sha in roots if sha]
    while queue:
        sha = queue.pop()
        if sha in seen:
            continue
        seen.add(sha)
        try:
            obj = store[sha.encode()]
        except KeyError:
            continue
        if isinstance(obj, Commit):
            queue.append(obj.tree.decode())
            queue.extend(parent.decode() for parent in obj.parents)
        elif isinstance(obj, Tree):
            queue.extend(entry.sha.decode() for entry in obj.iteritems())
    return seen


class Command(BaseCommand):
    help = "Delete Git objects that nothing refers to."

    def add_arguments(self, parser):
        parser.add_argument("--delete", action="store_true", help="Delete, rather than only report.")
        parser.add_argument("--grace-hours", type=int, default=24, help="Keep anything newer than this.")

    def handle(self, *args, delete, grace_hours, **options):
        cutoff = timezone.now() - timedelta(hours=grace_hours)
        total = 0
        for project in Project.objects.all():
            with transaction.atomic():
                # Nothing may add references while we decide: history changes take the
                # project lock, and edits to a draft take that draft's lock.
                service._lock(project)
                list(Draft.objects.select_for_update().filter(project=project))
                keep = reachable(project)
                stale = GitObject.objects.filter(project=project, created_at__lt=cutoff).exclude(sha__in=keep)
                count = stale.count()
                if delete and count:
                    stale.delete()
            if count:
                self.stdout.write(f"{project.slug}: {count} unreferenced objects")
            total += count
        self.stdout.write(f"{'Deleted' if delete else 'Would delete'} {total} objects.")
