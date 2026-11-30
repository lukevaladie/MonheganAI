from datetime import timedelta
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import User
from projects.models import Project
from projects.source_handoff import handoff
from serving.checks import ScanIssue
from serving.models import BuildReview, PlayerNote
from serving.jobs import revision_status
from workspace import service


class FoundationTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("captain", email="captain@example.com")
        service.create_project(self.owner, "Moon")
        self.game = Project.objects.get(slug="moon")
        service.write_file(self.owner, "moon", "index.html", "<title>Moon</title>")

    def save(self):
        sha = service.save_checkpoint(self.owner, "moon", "candidate")["checkpoint"]["id"]
        return service.resolve_checkpoint(self.game, sha)

    @override_settings(VERIFY_PUBLISHERS=True)
    def test_email_proof_and_versioned_terms(self):
        self.client.force_login(self.owner)
        with self.assertRaises(service.WorkspaceError):
            service.create_project(self.owner, "Before")
        with patch("accounts.verification.send_message", return_value=True) as send:
            self.assertEqual(self.client.post("/api/publisher/verify", {}, content_type="application/json").status_code, 200)
        token = parse_qs(urlsplit(send.call_args.args[2].splitlines()[-1]).fragment)["verify"][0]
        verify = lambda payload: self.client.post("/api/publisher/verify", payload, content_type="application/json")
        self.assertEqual(verify({"token": token}).status_code, 400)
        self.assertEqual(verify({"token": token, "terms": "1"}).status_code, 200)
        self.owner.refresh_from_db()
        service.create_project(self.owner, "After")
        self.assertEqual(self.owner.terms_version, "1")

    def test_source_record_is_private_immutable_and_retryable(self):
        sha = self.save()
        data = dict(repository="https://example.org/team/game", commit="a" * 40, instructions="Run npm ci and npm run build. Upload dist.")
        self.assertEqual(handoff(self.owner, "moon", sha, data), data)
        self.assertEqual(handoff(self.owner, "moon", sha, data), data)
        with self.assertRaises(service.WorkspaceError):
            handoff(self.owner, "moon", sha, {**data, "commit": "b"*40})
        guest = User.objects.create_user("outside")
        with self.assertRaises(service.WorkspaceError):
            handoff(guest, "moon", sha)
        self.assertNotIn("example.org", str(self.client.get(f"/api/arcade/moon?revision={sha}").content))

    def test_unplayable_root_does_not_replace_a_release(self):
        service.write_file(self.owner, "moon", "index.html", "<h1>Round one</h1>")
        old = self.save()
        service.publish_version(self.owner, "moon", old)
        service.move_file(self.owner, "moon", "index.html", "dist/index.html")
        new = self.save()
        self.assertEqual(revision_status(self.game, new)["status"], "flagged")
        with self.assertRaises(service.WorkspaceError):
            service.publish_version(self.owner, "moon", new)
        self.game.refresh_from_db()
        self.assertEqual(self.game.published_sha, old)

    @override_settings(PUBLISHER_DAILY_UPLOADS=3)
    def test_quota_spans_projects_and_rolls_back_edits(self):
        service.create_project(self.owner, "Moon Two")
        with self.assertRaises(service.WorkspaceError):
            service.write_file(self.owner, "moon-two", "extra.js", "const ok = true")
        self.assertFalse(any(x.get("path") == "extra.js" for x in service.list_files(self.owner, "moon-two")))

    @override_settings(MODERATION_EMAIL="ops@example.org")
    def test_weekly_rescan_survives_report_email_outage(self):
        sha = self.save()
        service.publish_version(self.owner, "moon", sha)
        review = BuildReview.objects.get(project=self.game, revision=sha)
        BuildReview.objects.filter(pk=review.pk).update(checked_at=timezone.now() - timedelta(days=8))
        report = PlayerNote.objects.create(project=self.game, revision=sha, kind="report", body="Test")
        command = "projects.management.commands.maintain_publications"
        with (
            patch(f"{command}.dispatch") as dispatch,
            patch("serving.moderation.send_message", return_value=False),
            patch(f"{command}.send_message") as alert,
        ):
            with self.assertRaisesMessage(CommandError, "Safety report notification delivery failed"):
                call_command("maintain_publications")
        dispatch.assert_called_once_with(retry=True)
        alert.assert_not_called()
        review.refresh_from_db()
        report.refresh_from_db()
        self.assertEqual(review.status, "pending")
        self.assertIsNone(report.notified_at)

    @override_settings(MODERATION_EMAIL="ops@example.org")
    def test_report_delivery_survives_scan_dispatch_failure(self):
        sha = self.save()
        BuildReview.objects.filter(project=self.game, revision=sha).update(status="pending")
        report = PlayerNote.objects.create(project=self.game, revision=sha, kind="report", body="Test")
        with (
            patch("projects.management.commands.maintain_publications.dispatch", side_effect=ScanIssue("Scan unavailable")),
            patch("serving.moderation.send_message", return_value=True),
        ):
            with self.assertRaisesMessage(CommandError, "Scan unavailable"):
                call_command("maintain_publications")
        report.refresh_from_db()
        self.assertIsNotNone(report.notified_at)

    @override_settings(GAMES_BASE_DOMAIN="games.test", MODERATION_EMAIL="ops@example.org")
    def test_direct_report_resolves_and_delivery_is_retryable(self):
        from serving.moderation import notify_report
        sha = self.save()
        response = self.client.post("/api/report-target", {"link": f"https://moon--cp-{sha[:12]}.games.test/?room=secret"}, content_type="application/json")
        self.assertEqual(response.json()["path"], f"/arcade/moon?revision={sha}#report")
        note = PlayerNote.objects.create(project=self.game, revision=sha, kind="report", body="Player text")
        with patch("serving.moderation.send_message", side_effect=[False, True]) as send:
            self.assertFalse(notify_report(note.pk))
            self.assertTrue(notify_report(note.pk))
            self.assertFalse(notify_report(note.pk))
            self.assertEqual(send.call_count, 2)
            self.assertNotIn("Player text", send.call_args.args[2])
