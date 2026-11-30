from datetime import timedelta
from uuid import uuid4

from django.contrib.admin.models import LogEntry
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from accounts.models import AccessToken, User
from projects.models import Membership, PlaySession, Project, Role
from serving.models import BuildReview, PlayerNote, ReleaseRecord
from .models import PublicPlay


class OperatorTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("operator", "operator@example.org", "console-test")
        self.maker = User.objects.create_user("maker", "m@example.org")
        self.game = Project.objects.create(name="Pond", slug="pond", created_by=self.maker, published_sha="a" * 40, listed=True)
        self.member = Membership.objects.create(project=self.game, user=self.maker, role=Role.OWNER)
        self.report = PlayerNote.objects.create(project=self.game, kind="report", revision=self.game.published_sha, body="Review this.")
        self.review = BuildReview.objects.create(project=self.game, revision=self.game.published_sha, status="approved")
        self.client.force_login(self.admin)

    def post(self, path, action, **fields):
        return self.client.post("/api/operator/" + path, {"action": action, **fields}, content_type="application/json")

    def test_views_and_mutations_require_platform_admin_and_csrf(self):
        staff = User.objects.create_user("staff", is_staff=True)
        for user in (None, self.maker, staff):
            self.client.logout()
            if user:
                self.client.force_login(user)
            self.assertFalse(self.client.get("/api/me").json()["platform_admin"])
            for path in ("overview", "users", f"users/{self.maker.pk}", "games", "games/pond", "reports",
                         f"reports/{self.report.pk}", "reviews"):
                self.assertEqual(self.client.get("/api/operator/" + path).status_code, 403, path)
            for path, action in ((f"users/{self.maker.pk}", "disable"), ("games/pond", "suspend"),
                                 (f"reports/{self.report.pk}", "resolve"), (f"reviews/{self.review.pk}", "recall")):
                self.assertEqual(self.post(path, action).status_code, 403)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.admin)
        self.assertEqual(csrf.post("/api/operator/games/pond", {"action": "suspend"}).status_code, 403)
        response = csrf.get("/api/operator/overview")
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["Cache-Control"])

    def test_directory_and_revocation(self):
        other = Client()
        other.force_login(self.maker)
        grant = PlaySession.objects.create(membership=self.member, session_id=other.session.session_key)
        _, raw = AccessToken.issue(self.maker, "test")
        path = f"users/{self.maker.pk}"
        self.assertEqual(self.client.get("/api/operator/users?q=m%40example.org").json()["count"], 1)
        self.assertEqual(self.client.get("/api/operator/games?member=maker").json()["items"][0]["slug"], "pond")
        self.assertTrue(self.post(path, "restrict").json()["restricted"])
        self.assertFalse(self.post(path, "restore").json()["restricted"])
        self.assertFalse(self.post(path, "disable").json()["active"])
        self.assertTrue(self.post(path, "enable").json()["active"])
        self.assertIsNone(other.get("/api/me").json()["user"])
        self.assertFalse(PlaySession.objects.filter(pk=grant.pk).exists())
        self.assertIsNone(AccessToken.authenticate(raw))
        self.assertEqual(self.post(f"users/{self.admin.pk}", "disable").status_code, 400)
        self.assertEqual(self.post(path, "promote").status_code, 400)
        closed = User.objects.create_user("closed.123", is_active=False)
        self.assertEqual(self.post(f"users/{closed.pk}", "enable").status_code, 400)
        self.assertEqual(LogEntry.objects.filter(user=self.admin).count(), 4)

    def test_game_status_and_moderation(self):
        rev = self.game.published_sha
        self.assertEqual(self.post("games/pond", "unpublish", revision="stale").status_code, 400)
        self.assertFalse(self.post("games/pond", "suspend", revision=rev).json()["listed"])
        self.assertEqual(self.post("games/pond", "list", revision=rev).status_code, 400)
        self.assertFalse(self.post("games/pond", "resume", revision=rev).json()["suspended"])
        self.assertTrue(self.post("games/pond", "list", revision=rev).json()["listed"])
        note = f"reports/{self.report.pk}"
        self.assertTrue(self.post(note, "resolve").json()["reviewed"])
        self.assertEqual(self.client.get("/api/operator/reports?status=open").json()["count"], 0)
        self.assertIsNone(self.post(note, "reopen").json()["reviewed"])
        review = f"reviews/{self.review.pk}"
        BuildReview.objects.filter(pk=self.review.pk).update(origins=["https://example.org"], origin_purpose="Scores")
        self.assertEqual(self.post(review, "approve", origins=[], purpose="Scores").status_code, 400)
        self.assertEqual(self.post(review, "approve", origins=["https://example.org"], purpose="Scores").status_code, 204)
        prior = BuildReview.objects.create(project=self.game, revision="b" * 40, status="approved")
        ReleaseRecord.objects.create(project=self.game, revision=prior.revision)
        self.assertEqual(self.post(review, "recall").status_code, 204)
        self.game.refresh_from_db()
        self.assertEqual(self.game.published_sha, prior.revision)
        self.assertEqual(self.post("games/pond", "unpublish", revision=prior.revision).json()["revision"], "")

    def test_stats_windows_deduplication_and_legacy_counts(self):
        now = timezone.now()
        browser = uuid4()
        pl = PublicPlay.objects
        pl.create(project=self.game, session=uuid4())
        for days, seconds in [(0, 40), (1, 60), (10, 80)]:
            pl.create(project=self.game, session=uuid4(), browser=browser, started_at=now-timedelta(days=days), active_seconds=seconds)
        another = Project.objects.create(name="Private", slug="private", created_by=self.maker, private=True)
        stats = self.client.get("/api/operator/overview?days=7").json()
        self.assertEqual((stats["totals"]["plays"], stats["totals"]["players"], stats["totals"]["seconds"]), (2, 1, 100))
        self.assertEqual((len(stats["daily"]), stats["all_plays"], stats["daily"][-2]["seconds"]), (7, 4, 60))
        self.assertEqual(stats["leaders"][0]["project__slug"], "pond")
        self.assertEqual(self.client.get("/api/operator/games/pond?days=30").json()["stats"]["totals"]["seconds"], 180)
        self.assertEqual(self.client.get(f"/api/operator/games/{another.slug}").json()["stats"]["all_plays"], 0)
        self.assertEqual(self.client.get("/api/operator/overview?days=bad").status_code, 400)
        self.assertEqual(self.client.get("/api/operator/users?page=x").status_code, 400)

    @override_settings(ROOT_URLCONF="config.urls_games", ALLOWED_HOSTS=[".games.test"], GAMES_BASE_DOMAIN="games.test")
    def test_heartbeat_is_bounded_monotonic_and_browser_scoped(self):
        session, browser = str(uuid4()), str(uuid4())

        def pulse(seconds, player=browser):
            return self.client.post("/_platform/play", {"game": self.game.pk, "session": session,
                "browser": player, "seconds": seconds}, content_type="application/json", HTTP_HOST="pond.games.test",
                headers={"Origin": "http://pond.games.test"})
        self.assertEqual(pulse(0).status_code, 204)
        PublicPlay.objects.update(started_at=timezone.now()-timedelta(seconds=60))
        for seconds in (35, 35, 5):
            self.assertEqual(pulse(seconds).status_code, 204)
        self.assertEqual(pulse(900, str(uuid4())).status_code, 204)
        self.assertEqual(PublicPlay.objects.get().active_seconds, 35)
        self.assertEqual(pulse(900).status_code, 204)
        self.assertLessEqual(PublicPlay.objects.get().active_seconds, 61)
        self.assertEqual(pulse(-1).status_code, 400)
