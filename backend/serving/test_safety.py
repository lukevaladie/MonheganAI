import base64
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import User
from projects.models import Project
from workspace import service

from . import checks
from .jobs import JOB_SECONDS, dispatch, reserve
from .models import BuildReview, ScanBatch, ScanMonth


class OfflineBrowserTests(TestCase):
    def test_missing_local_script_blocks_the_candidate(self):
        from django.conf import settings
        if settings.BROWSER_CHECK_MODE != "docker":
            self.skipTest("Exercised in the isolated browser CI step")
        from .jobs import revision_status
        creator = User.objects.create_user("browserfixture")
        service.create_project(creator, "Browser fixture")
        game = Project.objects.get(slug="browser-fixture")
        service.write_file(creator, game.slug, "index.html", '<title>Start</title><script src="game.js"></script>')
        sha = service.save_checkpoint(creator, game.slug, "Missing bundle")["checkpoint"]["revision"]
        self.assertEqual(revision_status(game, sha)["status"], "flagged")
        service.write_file(creator, game.slug, "game.js", "document.title = 'Loaded'")
        fixed = service.save_checkpoint(creator, game.slug, "Include bundle")["checkpoint"]["revision"]
        self.assertEqual(revision_status(game, fixed)["status"], "approved")
        self.assertTrue(BuildReview.objects.get(project=game, revision=fixed).browser_checked)


class ComputeBudgetTests(TestCase):
    @override_settings(SCAN_MONTHLY_SECONDS=JOB_SECONDS)
    def test_uncertain_dispatch_reuses_the_paid_reservation(self):
        with patch("serving.dispatch.start_batch", side_effect=[TimeoutError(), "accepted"]) as submit:
            with self.assertRaisesMessage(checks.ScanIssue, "TimeoutError"):
                dispatch()
            dispatch(retry=True)
        self.assertEqual(submit.call_args_list[0], submit.call_args_list[1])
        self.assertEqual(ScanMonth.objects.get().reserved_seconds, JOB_SECONDS)

    @override_settings(SCAN_MONTHLY_SECONDS=JOB_SECONDS)
    def test_one_batch_covers_pending_work_and_exhausts_the_allowance(self):
        batch = reserve()
        self.assertIsNone(reserve())
        batch.finished_at = timezone.now()
        batch.save(update_fields=["finished_at"])
        with self.assertRaisesMessage(checks.ScanIssue, "monthly scan allowance"):
            reserve()
        self.assertEqual(ScanMonth.objects.get().reserved_seconds, JOB_SECONDS)
        self.assertEqual(ScanBatch.objects.count(), 1)


class ScanCacheTests(TestCase):
    def test_content_engine_rules_and_file_type_control_reuse(self):
        generation = "ClamAV 1.4/1/first"
        inspected = []

        def respond(command, data=None):
            if command == b"VERSION":
                return generation
            self.assertEqual(command, b"INSTREAM")
            inspected.append(data)
            return "stream: OK"

        with patch.object(checks, "clamd", side_effect=respond):
            body = b"const jump = true;"
            checks.inspect_bytes("one.js", body, generation)
            checks.inspect_bytes("copy.js", body, generation)
            self.assertEqual(inspected, [body])
            generation = "ClamAV 1.4/2/second"
            checks.inspect_bytes("copy.js", body, generation)
            with patch.object(checks, "RULES", "different-browser-rules"):
                checks.inspect_bytes("copy.js", body, generation)
            checks.inspect_bytes("copy.txt", body, generation)
            checks.inspect_bytes("copy.js", b"const jump = false;", generation)
        self.assertEqual(inspected, [body, body, body, body, b"const jump = false;"])

    def test_invalid_wasm_and_service_workers_are_flagged(self):
        self.assertEqual(checks.browser_finding("empty.wasm", b"\x00asm\x01\x00\x00\x00"), "")
        self.assertIn("WebAssembly", checks.browser_finding("broken.wasm", b"\x00asm"))
        self.assertIn("service worker", checks.browser_finding("game.js", b"navigator.serviceWorker.register('/sw.js')"))


@override_settings(SCAN_MODE="inline", GAMES_BASE_DOMAIN="games.test", ALLOWED_HOSTS=[".games.test", "testserver"])
class SafetyGateTests(TestCase):
    def setUp(self):
        self.creator = User.objects.create_user("creator")
        service.create_project(self.creator, "Test moon")
        self.game = Project.objects.get(slug="test-moon")
        self.first = self.save("Approved track")
        service.publish_version(self.creator, self.game.slug, self.first)

    def save(self, text):
        service.write_file(self.creator, self.game.slug, "index.html", f"<h1>{text}</h1>")
        return service.save_checkpoint(self.creator, self.game.slug, text)["checkpoint"]["id"]

    def get_build(self, revision=None, path="/", **headers):
        label = self.game.slug + (f"--cp-{revision}" if revision else "")
        with override_settings(ROOT_URLCONF="config.urls_games"):
            return self.client.get(path, headers={"Host": f"{label}.games.test", **headers})

    def test_pending_scan_keeps_the_approved_release_available(self):
        with override_settings(SCAN_MODE="workflow", PLATFORM_SERVICE=False, DEBUG=True):
            next_revision = self.save("Next track")
            for dest in ("document", "iframe"):
                response = self.get_build(next_revision, **{"Sec-Fetch-Dest": dest})
                self.assertContains(response, "Refresh", status_code=503)
                self.assertTrue(response.has_header("Retry-After"))
                self.assertNotIn(b"<h1>", response.content)
            self.assertContains(self.get_build(), "Approved track")
        self.game.refresh_from_db()
        self.assertTrue(self.game.published_sha.startswith(self.first))

    def test_a_new_default_does_not_upgrade_an_existing_game_or_queued_checkpoint(self):
        from serving import versions
        with patch.object(versions, "CURRENT", "next"), override_settings(SCAN_MODE="workflow"):
            service.create_project(self.creator, "New default")
            self.assertEqual(Project.objects.get(slug="new-default").runtime_version, "next")
            checkpoint = self.save("Another v1 round")
            service.update_project_settings(self.creator, self.game.slug, {
                "service_origins": ["https://scores.example.org"], "service_purpose": "Scores",
            })
        review = BuildReview.objects.get(project=self.game, revision__startswith=checkpoint)
        self.assertEqual((review.runtime_version, review.origins, review.status), ("1", [], "pending"))
        self.assertContains(self.get_build(checkpoint), "Another v1 round")
        self.assertNotIn("scores.example.org", self.get_build(checkpoint)["Content-Security-Policy"])

    def test_new_scanner_generation_keeps_approved_revisions_and_the_release_available(self):
        # Sealed bytes approved under the current inspection policy keep serving through a
        # signature update. serving.test_hardening covers the weekly refresh and detections.
        next_revision = self.save("Previously checked preview")
        self.assertContains(self.get_build(next_revision), "Previously checked preview")
        ScanBatch.objects.create(engine="ClamAV 1.4/999/new-definitions", started_at=timezone.now())
        with override_settings(SCAN_MODE="workflow", PLATFORM_SERVICE=False, DEBUG=True):
            self.assertContains(self.get_build(next_revision), "Previously checked preview")
            self.assertContains(self.get_build(self.first), "Approved track")
            self.assertContains(self.get_build(), "Approved track")

    def test_unavailable_scanner_blocks_new_revision_and_publication(self):
        next_revision = self.save("Uninspected track")
        with patch("serving.checks.socket.create_connection", side_effect=ConnectionRefusedError()):
            response = self.get_build(next_revision)
            self.assertContains(response, "unavailable", status_code=503)
            self.assertNotIn(b"Uninspected track", response.content)
            with self.assertRaises(service.WorkspaceError):
                service.publish_version(self.creator, self.game.slug, next_revision)
            self.assertContains(self.get_build(), "Approved track")
        self.game.refresh_from_db()
        self.assertTrue(self.game.published_sha.startswith(self.first))

    def test_real_clamav_rejects_the_harmless_eicar_fixture(self):
        fixture = base64.b64decode(
            "WDVPIVAlQEFQWzRcUFpYNTQoUF4pN0NDKTd9JEVJQ0FSLVNUQU5EQVJELUFOVElWSVJVUy1URVNULUZJTEUhJEgrSCo="
        ).decode("ascii")
        service.write_file(self.creator, self.game.slug, "scanner-test.txt", fixture)
        flagged = self.save("Fixture revision")
        response = self.get_build(flagged, path="/scanner-test.txt", **{"Sec-Fetch-Dest": "iframe"})
        self.assertContains(response, "ClamAV detected", status_code=403)
        self.assertIn(b"eicar", response.content.lower())
        self.assertNotIn(fixture.encode(), response.content)
        with self.assertRaises(service.WorkspaceError):
            service.publish_version(self.creator, self.game.slug, flagged)
        self.assertContains(self.get_build(), "Approved track")

    def test_game_policy_preserves_relay_and_declared_services(self):
        service.update_project_settings(self.creator, self.game.slug, {
            "service_origins": ["https://scores.example.org", "wss://rooms.example.org"],
            "service_purpose": "Public score board and rooms",
        })
        self.assertNotIn("scores.example.org", self.get_build()["Content-Security-Policy"])
        candidate = self.save("External services requested")
        self.assertEqual(self.get_build(candidate).status_code, 503)
        review = BuildReview.objects.get(project=self.game, revision__startswith=candidate)
        self.assertEqual(review.origin_purpose, "Public score board and rooms")
        review.origins_approved = True
        review.save()
        for dest in ("document", "iframe"):
            response = self.get_build(candidate, **{"Sec-Fetch-Dest": dest})
            self.assertEqual(response.status_code, 200)
            directives = dict(part.strip().split(" ", 1) for part in response["Content-Security-Policy"].split(";"))
            self.assertIn("ws://localhost:8000/relay", directives["connect-src"].split())
            self.assertIn("https://scores.example.org", directives["connect-src"].split())
            self.assertIn("wss://rooms.example.org", directives["connect-src"].split())
            self.assertNotIn("*", directives["connect-src"].split())
            self.assertEqual(directives["frame-ancestors"], "*")

    def test_moderator_disable_applies_before_file_cache_and_sdk(self):
        from django.contrib.auth.models import Permission
        from django.urls import reverse

        newest = self.save("Recalled track")
        service.publish_version(self.creator, self.game.slug, newest)
        cached = self.get_build(newest)
        self.assertContains(cached, "Recalled track")
        moderator = User.objects.create_user("moderator", is_staff=True)
        moderator.user_permissions.add(Permission.objects.get(
            content_type__app_label="serving", codename="change_buildreview",
        ))
        self.client.force_login(moderator)
        review = BuildReview.objects.get(project=self.game, revision__startswith=newest)
        action = self.client.post(reverse("admin:serving_buildreview_changelist"), {
            "action": "disable", "_selected_action": [review.pk],
        })
        self.assertEqual(action.status_code, 302)
        self.client.logout()
        for path, headers in [
            ("/", {"If-None-Match": cached["ETag"]}),
            ("/", {"Sec-Fetch-Dest": "iframe"}),
            ("/_platform/sdk.js", {}),
        ]:
            response = self.get_build(newest, path=path, **headers)
            self.assertContains(response, "disabled", status_code=403)
            self.assertEqual(response["Cache-Control"], "no-store")
        self.assertContains(self.get_build(), "Approved track")
