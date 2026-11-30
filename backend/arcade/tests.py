import uuid
from urllib.parse import urlsplit

from django.test import TestCase, override_settings

from accounts.models import User
from projects.models import Project
from workspace import service
from workspace.models import Draft
from .models import PublicPlay


class PublicArcadeTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("maker")
        self.slug = service.create_project(self.owner, "Pond")["slug"]
        self.game = Project.objects.get(slug=self.slug)
        service.write_file(self.owner, self.slug, "index.html", "<html><head></head><body>Play</body></html>")
        service.write_file(self.owner, self.slug, "game.js", "let score = 0")
        service.save_checkpoint(self.owner, self.slug, "First round")
        self.publish()

    def publish(self):
        return service.publish_version(self.owner, self.slug, listed=True, player_mode="multiplayer",
                                       how_to_play="Move with the arrow keys.", cover_path="art/pond cover.png")

    def catalog(self):
        return self.client.get("/api/arcade").json()

    def record(self, session, host="pond.games.test", **headers):
        with override_settings(ROOT_URLCONF="config.urls_games", ALLOWED_HOSTS=[".games.test"], GAMES_BASE_DOMAIN="games.test"):
            return self.client.post("/_platform/play", {"game": self.game.pk, "session": session},
                                    content_type="application/json", HTTP_HOST=host,
                                    headers={"Origin": "http://" + host, **headers})

    def test_full_storage_accepts_existing_receipts_only(self):
        from unittest.mock import patch
        first = str(uuid.uuid4())
        self.assertEqual(self.record(first).status_code, 204)
        with patch("arcade.views.database_has_room", return_value=False):
            self.assertEqual(self.record(first).status_code, 204)
            self.assertEqual(self.record(str(uuid.uuid4())).status_code, 503)
        self.assertEqual(PublicPlay.objects.filter(project=self.game).count(), 1)

    def test_public_sessions_survive_refresh_retries_and_releases(self):
        first = str(uuid.uuid4())
        self.assertEqual(self.catalog()[0]["plays"], 0)
        self.assertEqual(self.record(first).status_code, 204)
        self.assertEqual(self.record(first).status_code, 204)
        service.write_file(self.owner, self.slug, "game.js", "let score = 1")
        service.save_checkpoint(self.owner, self.slug, "Second round")
        self.publish()
        self.assertEqual(self.record(first).status_code, 204)
        self.assertEqual(self.record(str(uuid.uuid4())).status_code, 204)
        entry, = self.catalog()
        self.assertEqual((entry["plays"], entry["made_by"], entry["player_mode"]), (2, ["maker"], "multiplayer"))
        self.assertEqual(entry["how_to_play"], "Move with the arrow keys.")
        self.assertEqual(urlsplit(entry["cover_url"]).path, "/art/pond%20cover.png")

    def test_only_public_published_html_carries_the_input_listener(self):
        self.game.refresh_from_db()
        draft = Draft.objects.get(project=self.game)
        with override_settings(ROOT_URLCONF="config.urls_games", ALLOWED_HOSTS=[".games.test"], GAMES_BASE_DOMAIN="games.test"):
            live = self.client.get("/?room=one", HTTP_HOST="pond.games.test")
            self.assertContains(live, '/_platform/play.js')
            self.assertNotContains(self.client.get("/game.js", HTTP_HOST="pond.games.test"), '/_platform/play.js')
            missing = self.client.get("/missing", HTTP_HOST="pond.games.test")
            self.assertEqual(missing.status_code, 404)
            for suffix in ["draft-" + draft.preview_key, "cp-" + self.game.published_sha[:12]]:
                host = "pond--" + suffix + ".games.test"
                self.assertNotContains(self.client.get("/?room=one", HTTP_HOST=host), '/_platform/play.js')
                self.assertEqual(self.record(str(uuid.uuid4()), host=host).status_code, 404)
        self.assertEqual(self.catalog()[0]["plays"], 0)

    def test_unlisted_shared_links_count_and_private_or_unpublished_games_do_not(self):
        Project.objects.filter(pk=self.game.pk).update(listed=False)
        self.assertEqual(self.catalog(), [])
        self.assertEqual(self.record(str(uuid.uuid4())).status_code, 204)
        Project.objects.filter(pk=self.game.pk).update(private=True, listed=True)
        self.assertEqual(self.catalog(), [])
        self.assertEqual(self.record(str(uuid.uuid4())).status_code, 404)
        Project.objects.filter(pk=self.game.pk).update(private=False, published_sha="")
        self.assertEqual(self.catalog(), [])
        self.assertEqual(self.record(str(uuid.uuid4())).status_code, 404)
        self.assertEqual(PublicPlay.objects.count(), 1)

    def test_foreign_origin_or_invalid_session_cannot_record(self):
        self.assertEqual(self.record(str(uuid.uuid4()), Origin="https://elsewhere.test").status_code, 403)
        self.assertEqual(self.record("invalid").status_code, 400)
        self.assertEqual(self.record(str(uuid.uuid4()), host="other.games.test").status_code, 404)
        self.assertEqual(PublicPlay.objects.count(), 0)

    def test_catalog_metadata_requires_owner_and_same_game_image_path(self):
        from projects.models import Membership, Role
        friend = User.objects.create_user("friend")
        Membership.objects.create(project=self.game, user=friend, role=Role.EDITOR, can_accept_proposals=True)
        self.client.force_login(friend)
        self.assertEqual(self.client.patch("/api/projects/pond", {"player_mode": "solo"}, content_type="application/json").status_code, 400)
        self.client.force_login(self.owner)
        for path in ["//other.site/a.png", "https://other.site/a.png", "../cover.png", "game.js"]:
            self.assertEqual(self.client.patch("/api/projects/pond", {"cover_path": path}, content_type="application/json").status_code, 400)
        updated = self.client.patch("/api/projects/pond", {"cover_path": "", "player_mode": "solo"}, content_type="application/json")
        self.assertEqual(updated.status_code, 200)
        self.assertIsNone(self.catalog()[0]["cover_url"])
        self.assertEqual(self.catalog()[0]["player_mode"], "solo")

    def test_the_publisher_chooses_a_mode_name_or_a_player_count(self):
        self.client.force_login(self.owner)
        def patch(**fields):
            return self.client.patch("/api/projects/pond", fields, content_type="application/json")
        self.assertEqual(patch(player_mode="both").status_code, 200)
        self.assertEqual((self.catalog()[0]["player_mode"], self.catalog()[0]["max_players"]), ("both", None))
        self.assertEqual(patch(max_players=4).status_code, 200)
        self.assertEqual(self.catalog()[0]["max_players"], 4)
        self.assertEqual(patch(max_players="8").status_code, 200)           # the editor sends text
        self.assertEqual(self.catalog()[0]["max_players"], 8)
        for bad in (1, 100, -3, "many", True):
            self.assertEqual(patch(max_players=bad).status_code, 400, bad)
        self.assertEqual(patch(player_mode="solo").status_code, 200)        # a count means nothing for one player
        self.assertIsNone(self.catalog()[0]["max_players"])
        self.assertEqual(patch(max_players=4).status_code, 400)
        self.assertEqual(patch(player_mode="multiplayer", max_players=6).status_code, 200)
        self.assertEqual(patch(max_players=0).status_code, 200)             # zero clears the count
        self.assertIsNone(self.catalog()[0]["max_players"])
        self.assertEqual(patch(player_mode="everyone").status_code, 400)
