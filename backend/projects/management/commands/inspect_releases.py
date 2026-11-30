"""Check existing published revisions before rolling the serving gate into production."""
import time

from django.core.management.base import BaseCommand, CommandError

from projects.models import Project
from serving.jobs import revision_status
from serving.review import review_for
from gitstore.store import PostgresObjectStore


class Command(BaseCommand):
    help = "Queue existing published games together and verify them before rollout."

    def handle(self, *args, **options):
        games = list(Project.objects.filter(suspended=False).exclude(published_sha=""))
        for game in games:
            store = PostgresObjectStore(game.pk)
            review_for(game, store[game.published_sha.encode()].tree, game.published_sha)
        deadline = time.monotonic() + 360
        waiting = games
        first = True
        while waiting:
            pending = []
            for game in waiting:
                result = revision_status(game, game.published_sha, retry=first)
                if result["status"] == "approved":
                    self.stdout.write(f"{game.slug} {game.published_sha[:12]} — {result['detail']}")
                elif result["status"] == "pending":
                    pending.append(game)
                else:
                    raise CommandError(f"{game.slug}: {result['detail']}")
            first = False
            waiting = pending
            if waiting:
                if time.monotonic() >= deadline:
                    raise CommandError("Release inspections did not finish. Check the workflow run and retry deployment.")
                time.sleep(5)
