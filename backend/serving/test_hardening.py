"""Response rules on game hosts and the platform, and how inspection spends its allowance."""
from datetime import timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import User
from projects.models import Project
from workspace import service

from .jobs import JOB_SECONDS, MIN_JOB_SECONDS, reserve, run_batch
from .models import BuildReview, ScanBatch, ScanMonth

games = override_settings(ROOT_URLCONF="config.urls_games", ALLOWED_HOSTS=[".games.test"], GAMES_BASE_DOMAIN="games.test")


class GameHostTests(TestCase):
    def setUp(self):
        cache.clear()
        self.creator = User.objects.create_user("creator")
        service.create_project(self.creator, "Moon")
        self.game = Project.objects.get(slug="moon")
        service.write_file(self.creator, "moon", "index.html", "<h1>Moon</h1>")
        service.write_file(self.creator, "moon", "server/rules.json", '{"seats": 2}')
        service.write_file(self.creator, "moon", "server/notes.txt", "public")
        self.revision = service.save_checkpoint(self.creator, "moon", "Start")["checkpoint"]["id"]

    def get(self, path):
        with games:
            return self.client.get(path, headers={"Host": f"moon--cp-{self.revision}.games.test"})

    def test_match_rules_cannot_be_read_through_another_spelling_of_their_path(self):
        with patch("serving.review.validate_match_rules"):
            self.assertEqual(self.get("/").status_code, 200)
            self.assertEqual(self.get("/server/notes.txt").status_code, 200)
            for path in ("/server/rules.json", "/server//rules.json", "//server/rules.json", "/server/./rules.json",
                         "/server///rules.json", "/./server/rules.json"):
                self.assertEqual(self.get(path).status_code, 404, path)

    def test_games_cannot_open_peer_connections_or_device_pickers(self):
        with patch("serving.review.validate_match_rules"):
            response = self.get("/")
        self.assertIn("webrtc 'block'", response["Content-Security-Policy"])
        for feature in ("display-capture=()", "hid=()", "serial=()", "bluetooth=()", "camera=()"):
            self.assertIn(feature, response["Permissions-Policy"])


class PlatformHeaderTests(TestCase):
    def test_platform_pages_limit_scripts_frames_and_framing(self):
        response = self.client.get("/authorize-agent")
        policy = dict(part.strip().split(" ", 1) for part in response["Content-Security-Policy"].split(";"))
        self.assertEqual(policy["script-src"], "'self'")           # so a script address cannot run from a redirect
        self.assertEqual(policy["frame-ancestors"], "'none'")
        self.assertIn("games.localhost", policy["frame-src"])      # previews may only show the games domain
        self.assertNotIn("*", policy["frame-src"].replace("*.games.localhost", ""))

    @override_settings(OPERATOR_EMAIL="security@example.org", PLATFORM_ORIGIN="https://arcade.example")
    def test_security_contact_is_published_when_the_operator_sets_one(self):
        response = self.client.get("/.well-known/security.txt")
        self.assertContains(response, "Contact: mailto:security@example.org")
        self.assertContains(response, "Expires: ")
        with override_settings(OPERATOR_EMAIL=""):
            self.assertEqual(self.client.get("/.well-known/security.txt").status_code, 404)


class PinnedRevisionTests(TestCase):
    """A pinned link keeps serving sealed, approved bytes while only scanner signatures change."""

    def setUp(self):
        self.creator = User.objects.create_user("creator")
        service.create_project(self.creator, "Moon")
        self.game = Project.objects.get(slug="moon")
        service.write_file(self.creator, "moon", "index.html", "<h1>Pinned lesson</h1>")
        self.revision = service.save_checkpoint(self.creator, "moon", "Lesson")["checkpoint"]["id"]

    def get(self):
        with games:
            return self.client.get("/", headers={"Host": f"moon--cp-{self.revision}.games.test"})

    def test_a_signature_update_keeps_the_link_up_and_queues_a_weekly_refresh(self):
        self.assertContains(self.get(), "Pinned lesson")                       # inspected inline and approved
        review = BuildReview.objects.get(project=self.game, revision__startswith=self.revision)
        ScanBatch.objects.create(engine="ClamAV 1.4/999/new-definitions", started_at=timezone.now())
        with override_settings(SCAN_MODE="workflow", PLATFORM_SERVICE=False, DEBUG=True):
            self.assertContains(self.get(), "Pinned lesson")
            review.refresh_from_db()
            self.assertEqual(review.status, "approved")                        # checked within the week
            BuildReview.objects.filter(pk=review.pk).update(checked_at=timezone.now() - timedelta(days=8))
            self.assertContains(self.get(), "Pinned lesson")                   # still up
            review.refresh_from_db()
            self.assertEqual(review.status, "pending")                         # and waiting for the hourly run

    def test_a_detection_still_takes_the_link_down(self):
        self.assertContains(self.get(), "Pinned lesson")
        review = BuildReview.objects.get(project=self.game, revision__startswith=self.revision)
        # What a positive detection records: flagged, with the file count cleared.
        BuildReview.objects.filter(pk=review.pk).update(status="flagged", file_count=0, detail="index.html: detected")
        ScanBatch.objects.create(engine=review.engine, started_at=timezone.now())
        with override_settings(SCAN_MODE="workflow", PLATFORM_SERVICE=False, DEBUG=True):
            self.assertEqual(self.get().status_code, 403)

    def test_a_revision_that_was_never_approved_is_not_served(self):
        service.write_file(self.creator, "moon", "index.html", "<h1>Unchecked</h1>")
        with override_settings(SCAN_MODE="workflow", PLATFORM_SERVICE=False, DEBUG=True):
            self.revision = service.save_checkpoint(self.creator, "moon", "Next")["checkpoint"]["id"]
            response = self.get()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn(b"Unchecked", response.content)


class AllowanceTests(TestCase):
    def test_a_finished_batch_returns_the_time_it_did_not_use(self):
        batch = reserve()
        self.assertEqual(ScanMonth.objects.get().reserved_seconds, JOB_SECONDS)
        with patch("serving.checks.scanner_version", return_value="ClamAV 1.4/1/test"):
            run_batch(str(batch.pk))
        batch.refresh_from_db()
        self.assertEqual(batch.charged_seconds, MIN_JOB_SECONDS)
        self.assertEqual(ScanMonth.objects.get().reserved_seconds, MIN_JOB_SECONDS)
        from .jobs import settle
        settle(batch.pk)                                                        # settling twice returns nothing more
        self.assertEqual(ScanMonth.objects.get().reserved_seconds, MIN_JOB_SECONDS)

    def test_a_batch_that_never_finished_keeps_its_whole_reservation(self):
        reserve()
        self.assertEqual(ScanMonth.objects.get().reserved_seconds, JOB_SECONDS)

    @override_settings(PUBLISHER_MONTHLY_SCANS=2)
    def test_one_publisher_cannot_spend_the_whole_installations_inspections(self):
        creator = User.objects.create_user("busy")
        service.create_project(creator, "Busy")
        for n in range(2):
            service.write_file(creator, "busy", "index.html", f"<h1>{n}</h1>")
            service.save_checkpoint(creator, "busy", f"Save {n}")
        service.write_file(creator, "busy", "index.html", "<h1>one too many</h1>")
        with self.assertRaisesMessage(service.WorkspaceError, "inspections for the month"):
            service.save_checkpoint(creator, "busy", "Third")

    def test_a_signature_refresh_does_not_pay_for_the_browser_again(self):
        creator = User.objects.create_user("maker")
        service.create_project(creator, "Maker")
        service.write_file(creator, "maker", "index.html", "<h1>Maker</h1>")
        sha = service.save_checkpoint(creator, "maker", "Start")["checkpoint"]["revision"]
        game = Project.objects.get(slug="maker")
        from gitstore.store import PostgresObjectStore
        from .jobs import revision_status
        from .review import CHECK_POLICY, inspect_build
        with override_settings(BROWSER_CHECK_MODE="docker"), patch("serving.browser.inspect_browser", return_value=True) as browser:
            self.assertEqual(revision_status(game, sha)["status"], "approved")
            self.assertEqual(browser.call_count, 1)
            review = BuildReview.objects.get(project=game, revision=sha)
            self.assertTrue(review.browser_checked and review.browser_policy == CHECK_POLICY)
            BuildReview.objects.filter(pk=review.pk).update(status="pending", engine="ClamAV 1.4/0/older")
            review.refresh_from_db()
            inspect_build(review, PostgresObjectStore(game.pk))
            self.assertEqual(browser.call_count, 1)                             # same sealed bytes, same policy
            self.assertEqual(BuildReview.objects.get(pk=review.pk).status, "approved")
