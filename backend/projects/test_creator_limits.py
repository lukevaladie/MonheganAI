from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch

from django.db import close_old_connections, connections
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from accounts.models import User
from projects.management.commands.maintain_publications import notify_hosted_traffic
from projects.models import Invite, Membership, Project, PublisherUsage, Role
from projects.traffic import record_bytes
from workspace import service


class CreatorLimitsTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("creator")
        service.create_project(self.owner, "Moon")
        self.game = Project.objects.get(slug="moon")

    def test_profile_reservations_and_player_promotion(self):
        self.assertIn(self.client.get("/api/account/limits").status_code, (401, 403))
        self.client.force_login(self.owner)
        editor = User.objects.create_user("editor")
        player = User.objects.create_user("player")
        Membership.objects.create(project=self.game, user=editor, role=Role.EDITOR)
        Membership.objects.create(project=self.game, user=player, role=Role.PLAYER)
        service.create_project_invite(self.owner, "moon", Role.OWNER)
        service.create_project_invite(self.owner, "moon", Role.PLAYER)
        with self.assertRaisesMessage(service.WorkspaceError, "collaborators"):
            service.create_project_invite(self.owner, "moon", Role.CONTRIBUTOR)
        response = self.client.patch(f"/api/projects/moon/members/{player.pk}", {"role": Role.OWNER},
                                     content_type="application/json")
        self.assertEqual(response.status_code, 400)
        record_bytes(self.owner.pk, 1234)
        record_bytes(self.owner.pk, 66)
        record_bytes(editor.pk, 6000)
        summary = self.client.get("/api/account/limits").json()
        self.assertEqual(summary["projects"], [{"name": "Moon", "slug": "moon", "collaborators": 1, "reserved": 1}])
        self.assertEqual(summary["games"], {"used": 1, "limit": 5})
        self.assertEqual(summary["uploads"], {"used": 1, "limit": 50})
        self.assertEqual(summary["monthly_traffic_bytes"], 1300)
        self.assertEqual(summary["storage"]["limit"], 100 * 1024**2)
        self.assertEqual(summary["daily_scans"]["limit"], 10)
        self.assertEqual(summary["monthly_scans"]["limit"], 40)
        self.assertEqual(summary["rooms_per_engine"], 2)

    @override_settings(PROJECT_COLLABORATORS=0, PUBLISHER_GAMES=0)
    def test_lower_limits_preserve_existing_game_and_issued_invite(self):
        code = Invite.objects.create(project=self.game, role=Role.EDITOR, created_by=self.owner).code
        editor = User.objects.create_user("editor")
        self.client.force_login(editor)
        self.assertEqual(self.client.post(f"/api/invites/{code}").status_code, 200)
        self.assertTrue(self.game.memberships.filter(user=editor, role=Role.EDITOR).exists())
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get("/api/account/limits").json()["projects"][0]["collaborators"], 1)
        with self.assertRaisesMessage(service.WorkspaceError, "hosted game limit"):
            service.create_project(self.owner, "Second")
        self.assertEqual(PublisherUsage.objects.get(owner=self.owner).uploads, 1)

    @override_settings(PUBLISHER_TRAFFIC_ALERT_BYTES=100, MODERATION_EMAIL="ops@example.com")
    def test_traffic_alert_retries_once_per_month_without_blocking_play(self):
        today = timezone.localdate()
        record_bytes(self.owner.pk, 120)
        with patch("projects.management.commands.maintain_publications.send_message", side_effect=[False, True]) as mail:
            self.assertFalse(notify_hosted_traffic(today))
            self.assertTrue(notify_hosted_traffic(today))
            record_bytes(self.owner.pk, 60)
            self.assertTrue(notify_hosted_traffic(today))
            self.assertEqual(mail.call_count, 2)
        previous = today.replace(day=1) - timedelta(days=1)
        PublisherUsage.objects.create(owner=self.owner, day=previous, scans=12, traffic_bytes=1000)
        self.client.force_login(self.owner)
        profile = self.client.get("/api/account/limits").json()
        self.assertEqual(profile["monthly_scans"]["used"], 0)
        self.assertEqual(profile["monthly_traffic_bytes"], 180)


class CreatorConcurrencyTests(TransactionTestCase):
    @override_settings(PUBLISHER_GAMES=1, PROJECT_COLLABORATORS=1)
    def test_simultaneous_creations_and_invites_share_the_last_place(self):
        owner = User.objects.create_user("creator")

        def race(operation):
            start = Barrier(2)
            def attempt(number):
                close_old_connections()
                try:
                    start.wait(timeout=5)
                    operation(number)
                    return True
                except service.WorkspaceError:
                    return False
                finally:
                    connections.close_all()
            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertCountEqual(pool.map(attempt, [1, 2]), [True, False])

        race(lambda number: service.create_project(owner, f"Game {number}"))
        game = Project.objects.get(created_by=owner)
        race(lambda _: service.create_project_invite(owner, game.slug, Role.EDITOR))
        self.assertEqual(game.invites.count(), 1)
