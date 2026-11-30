import json

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core import signing
from django.test import Client, TestCase, override_settings

from accounts.models import HostingPlan, User
from workspace import service
from workspace.models import Draft

from . import tokens
from .models import Environment, Player, StoreEntry

games = override_settings(
    ROOT_URLCONF="config.urls_games", ALLOWED_HOSTS=[".games.test"], GAMES_BASE_DOMAIN="games.test"
)


class GameDataFixture:
    live = "racer.games.test"

    def setUp(self):
        self.owner = User.objects.create_user("owner")
        service.create_project(self.owner, "Racer", slug="racer")
        service.write_file(self.owner, "racer", "index.html", "<h1>Racer</h1>")
        service.save_checkpoint(self.owner, "racer", "Start")
        service.publish_version(self.owner, "racer")
        self.project, _ = service.get_project(self.owner, "racer")
        self.draft = f"racer--draft-{Draft.objects.get().preview_key}.games.test"

    def call(self, method, path, host=None, token=None, body=None):
        headers = {"host": host or self.live}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        send = getattr(self.client, method)
        return send(path, json.dumps(body) if body is not None else None, content_type="application/json", headers=headers)

    def session(self, host=None, **body):
        return self.call("post", "/_platform/session", host, body=body).json()


@games
class GameDataTestCase(GameDataFixture, TestCase):
    pass


class MatchPlanTests(GameDataTestCase):
    def test_match_host_uses_the_game_creators_current_match_allowance(self):
        rules = settings.BASE_DIR.parent / "examples/air-hockey/server/rules.json"
        service.write_file(self.owner, "racer", "server/rules.json", rules.read_text(encoding="utf-8"))
        revision = service.save_checkpoint(self.owner, "racer", "Multiplayer")["checkpoint"]["revision"]
        service.publish_version(self.owner, "racer", revision)
        token = self.session()["token"]
        plan = HostingPlan.objects.create(name="Matches", server_matches=0, relay_rooms=5)
        User.objects.filter(pk=self.owner.pk).update(hosting_plan=plan)

        def seat(room):
            return self.call("post", "/_platform/match-seat", token=token, body={"room": room, "revision": revision})

        self.assertEqual(seat("first").status_code, 409)
        HostingPlan.objects.filter(pk=plan.pk).update(server_matches=1)
        self.assertEqual(seat("first").status_code, 200)
        self.assertEqual(seat("second").status_code, 409)


class SessionTests(GameDataTestCase):
    def test_a_new_browser_becomes_a_guest_and_stays_that_guest(self):
        first = self.session()
        self.assertTrue(first["player"]["guest"])
        self.assertEqual(first["environment"], "live")
        again = self.session(token=first["token"])
        self.assertEqual(again["player"], first["player"])
        self.assertEqual(Player.objects.count(), 0)  # visiting alone stores nothing
        self.assertNotEqual(self.session()["player"]["id"], first["player"]["id"])

    def test_a_signed_in_person_arrives_as_themselves(self):
        handoff = tokens.handoff_token(self.owner, self.project, "live")
        arrived = self.session(handoff=handoff)
        self.assertEqual(arrived["player"], {"id": arrived["player"]["id"], "name": "owner", "guest": False})
        self.assertEqual(self.session(handoff=handoff)["player"]["id"], arrived["player"]["id"])

    def account_save(self):
        handoff = tokens.handoff_token(self.owner, self.project, "live")
        token = self.session(handoff=handoff)["token"]
        self.assertEqual(self.call("put", "/_platform/store/player/score", token=token, body={"value": 17}).status_code, 200)
        return token, handoff

    def assert_player_revoked(self, token, handoff):
        path = "/_platform/store/player/score"
        self.assertEqual(self.call("get", path, token=token).status_code, 401)
        self.assertEqual(self.call("put", path, token=token, body={"value": 18}).status_code, 401)
        self.assertTrue(self.session(token=token, handoff=handoff)["player"]["guest"])

    def test_password_reset_revokes_player_and_handoff_but_preserves_saves(self):
        token, handoff = self.account_save()
        with self.settings(ROOT_URLCONF="config.urls", ALLOWED_HOSTS=["testserver"]):
            response = Client().post("/api/password/reset/confirm", {
                "uid": self.owner.pk, "token": default_token_generator.make_token(self.owner),
                "password": "fresh-player-passphrase"}, content_type="application/json")
        self.assertEqual(response.status_code, 204)
        self.assert_player_revoked(token, handoff)
        self.owner.refresh_from_db()
        fresh = self.session(handoff=tokens.handoff_token(self.owner, self.project, "live"))
        self.assertEqual(self.call("get", "/_platform/store/player/score", token=fresh["token"]).json()["value"], 17)

    def test_disabled_and_reenabled_account_cannot_reuse_player_credentials(self):
        token, handoff = self.account_save()
        staff = User.objects.create_superuser(username="operator")
        client = Client()
        client.force_login(staff)
        for action in ("disable", "enable"):
            with self.settings(ROOT_URLCONF="config.urls", ALLOWED_HOSTS=["testserver"]):
                result = client.post(f"/api/operator/users/{self.owner.pk}", {"action": action},
                                     content_type="application/json")
            self.assertEqual(result.status_code, 200)
            self.assert_player_revoked(token, handoff)

    def test_legacy_guest_keeps_saves_and_legacy_account_requires_fresh_handoff(self):
        token, _ = self.account_save()
        payload = signing.loads(token, salt=tokens.PLAYER_SALT)
        payload.pop("account", None)
        old_token = signing.dumps(payload, salt=tokens.PLAYER_SALT)
        old_handoff = signing.dumps({"u": self.owner.pk, "g": self.project.pk, "e": "live"}, salt=tokens.HANDOFF_SALT)
        self.assert_player_revoked(old_token, old_handoff)
        guest = Player.objects.create(project=self.project, name="Returning guest")
        StoreEntry.objects.create(project=self.project, environment=Environment.LIVE, player=guest,
                                  key="score", value=23, size=2)
        old_guest = signing.dumps({"g": self.project.pk, "e": "live", "i": guest.public_id, "n": guest.name},
                                  salt=tokens.PLAYER_SALT)
        renewed = self.session(token=old_guest)
        self.assertEqual(renewed["player"], guest.describe())
        self.assertEqual(self.call("get", "/_platform/store/player/score", token=renewed["token"]).json()["value"], 23)

    def test_tokens_for_one_game_are_refused_by_another(self):
        service.create_project(self.owner, "Other", slug="other")
        other, _ = service.get_project(self.owner, "other")
        elsewhere = self.session(handoff=tokens.handoff_token(self.owner, other, "live"))
        self.assertTrue(elsewhere["player"]["guest"])
        stranger = Player.objects.create(project=other, name="x")
        refused = self.call("get", "/_platform/store/player", token=tokens.player_token(stranger, "live"))
        self.assertEqual(refused.status_code, 401)

    def test_what_a_draft_was_given_is_refused_by_the_published_game(self):
        """Draft code is less trusted than the published game, and must not reach live saves."""
        in_draft = self.session(self.draft, handoff=tokens.handoff_token(self.owner, self.project, "test"))
        self.assertFalse(in_draft["player"]["guest"])
        self.assertEqual(self.call("get", "/_platform/store/player", token=in_draft["token"]).status_code, 401)
        replayed = self.session(handoff=tokens.handoff_token(self.owner, self.project, "test"))
        self.assertTrue(replayed["player"]["guest"])

    def test_knowing_a_games_name_is_not_enough(self):
        for host in ["racer--draft-aaaaaaaaaaaa.games.test", "racer--cp-000000000000.games.test", "nope.games.test"]:
            self.assertEqual(self.call("post", "/_platform/session", host, body={}).status_code, 404, host)
        service.unpublish(self.owner, "racer")
        self.assertEqual(self.call("post", "/_platform/session", body={}).status_code, 404)

    def test_odd_request_bodies_are_not_errors(self):
        self.assertTrue(self.session(token=5, handoff=["x"])["player"]["guest"])
        self.assertTrue(self.call("post", "/_platform/session", body=[1, 2]).json()["player"]["guest"])

    def test_full_storage_refuses_new_guest_rows(self):
        from unittest.mock import patch
        token = self.session()["token"]
        with patch("projects.publishing.database_has_room", return_value=False):
            response = self.call("put", "/_platform/player", token=token, body={"name": "Ada"})
            self.assertEqual(response.status_code, 413)
        self.assertFalse(Player.objects.exists())

    def test_a_player_can_be_renamed(self):
        token = self.session()["token"]
        renamed = self.call("put", "/_platform/player", token=token, body={"name": "  Ada   L  "}).json()
        self.assertEqual(renamed["player"]["name"], "Ada L")
        self.assertEqual(self.session(token=token)["player"]["name"], "Ada L")

    def test_the_sdk_is_served_from_the_games_address(self):
        response = self.client.get("/_platform/sdk.js", headers={"host": self.live})
        self.assertEqual(response["Content-Type"], "text/javascript; charset=utf-8")
        self.assertIn(b"export async function joinRoom", b"".join(response.streaming_content))


class StoreTests(GameDataTestCase):
    def test_values_need_a_session(self):
        self.assertEqual(self.call("get", "/_platform/store/player/progress").status_code, 401)

    def test_player_values_are_private_and_game_values_are_shared(self):
        ada, ben = self.session()["token"], self.session()["token"]
        self.call("put", "/_platform/store/player/progress", token=ada, body={"value": {"level": 3}})
        self.call("put", "/_platform/store/game/town", token=ada, body={"value": ["mill"]})

        self.assertEqual(Player.objects.count(), 1)  # only the guest who saved something
        self.assertEqual(self.call("get", "/_platform/store/player/progress", token=ada).json()["value"], {"level": 3})
        self.assertEqual(self.call("get", "/_platform/store/player/progress", token=ben).json(), {"found": False, "value": None})
        self.assertEqual(self.call("get", "/_platform/store/game/town", token=ben).json()["value"], ["mill"])
        self.assertEqual(self.call("get", "/_platform/store/game", token=ben).json(), {"keys": ["town"]})

        self.call("put", "/_platform/store/game/town", token=ben, body={"value": ["mill", "inn"]})
        self.call("delete", "/_platform/store/player/progress", token=ada)
        self.assertEqual(self.call("get", "/_platform/store/game/town", token=ada).json()["value"], ["mill", "inn"])
        self.assertFalse(self.call("get", "/_platform/store/player/progress", token=ada).json()["found"])

    def test_drafts_use_test_data_and_cannot_touch_the_live_game(self):
        arrived = lambda host, env: self.session(host, handoff=tokens.handoff_token(self.owner, self.project, env))
        live, test = arrived(self.live, "live"), arrived(self.draft, "test")
        self.assertEqual((live["environment"], test["environment"]), ("live", "test"))
        self.call("put", "/_platform/store/game/town", self.live, live["token"], {"value": "real"})
        self.call("put", "/_platform/store/game/town", self.draft, test["token"], {"value": "experiment"})
        self.assertEqual(self.call("get", "/_platform/store/game/town", self.live, live["token"]).json()["value"], "real")
        self.assertEqual(self.call("get", "/_platform/store/game/town", self.draft, test["token"]).json()["value"], "experiment")

    def test_saved_data_outlives_a_restore_of_older_code(self):
        token = self.session()["token"]
        self.call("put", "/_platform/store/game/town", token=token, body={"value": "built"})
        service.write_file(self.owner, "racer", "index.html", "<h1>Racer 2</h1>")
        service.save_checkpoint(self.owner, "racer", "Second")
        service.publish_version(self.owner, "racer", checkpoint=service.list_checkpoints(self.owner, "racer")[-1]["id"])
        self.assertEqual(self.call("get", "/_platform/store/game/town", token=token).json()["value"], "built")

    def test_saving_null_removes_the_key(self):
        token = self.session()["token"]
        self.assertEqual(self.call("put", "/_platform/store/player/a", token=token, body={"value": None}).status_code, 200)
        self.call("put", "/_platform/store/player/a", token=token, body={"value": 1})
        self.assertEqual(self.call("put", "/_platform/store/player/a", token=token, body={"value": None}).status_code, 200)
        self.assertFalse(self.call("get", "/_platform/store/player/a", token=token).json()["found"])
        nul = self.call("put", "/_platform/store/player/a", token=token, body={"value": "a\u0000b"})
        self.assertEqual(nul.status_code, 400)

    def test_bad_keys_and_oversized_values_are_refused(self):
        token = self.session()["token"]
        self.assertEqual(self.call("put", "/_platform/store/player/a b", token=token, body={"value": 1}).status_code, 400)
        big = self.call("put", "/_platform/store/player/big", token=token, body={"value": "x" * 70000})
        self.assertEqual(big.status_code, 413)
        self.assertEqual(self.call("get", "/_platform/store/elsewhere/k", token=token).status_code, 404)

    def test_room_ticket_names_the_player_room_and_version(self):
        token = self.session(self.draft)["token"]
        reply = self.call("post", "/_platform/room-ticket", self.draft, token, {"room": "lobby"}).json()
        self.assertEqual(reply["url"], "ws://localhost:8000/relay")
        ticket = tokens.read_room_ticket(reply["ticket"])
        self.assertEqual((ticket["room"], ticket["label"]), ("lobby", self.draft.split(".")[0]))
        bad = self.call("post", "/_platform/room-ticket", self.draft, token, {"room": "no spaces"})
        self.assertEqual(bad.status_code, 400)
