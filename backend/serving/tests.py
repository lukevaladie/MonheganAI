from django.test import SimpleTestCase, TestCase, override_settings

from accounts.models import User
from workspace import service
from workspace.models import Draft

from .addresses import Target, parse_host

games = override_settings(
    ROOT_URLCONF="config.urls_games", ALLOWED_HOSTS=[".games.test"], GAMES_BASE_DOMAIN="games.test"
)


@games
class GamesServiceRoutingTests(TestCase):
    def test_health_check_answers_on_a_game_subdomain(self):
        response = self.client.get("/healthz", headers={"host": "racer.games.test"})
        self.assertEqual(response.status_code, 200)

    def test_admin_and_api_are_not_reachable(self):
        for path in ["/admin/", "/api/me", "/git/racer.git/info/refs"]:
            response = self.client.get(path, headers={"host": "racer.games.test"})
            self.assertEqual(response.status_code, 404, path)


@override_settings(GAMES_BASE_DOMAIN="games.test")
class AddressTests(SimpleTestCase):
    @override_settings(PLATFORM_ORIGIN="https://arcade.test", RENDER_EXTERNAL_HOSTNAME="platform.onrender.com",
                       ALLOWED_HOSTS=["arcade.test", "platform.onrender.com"])
    def test_old_platform_invitation_uses_the_custom_domain(self):
        response = self.client.get("/signup?invite=demo", HTTP_HOST="platform.onrender.com")
        self.assertEqual(response.url, "https://arcade.test/signup?invite=demo")

    @override_settings(SINGLE_GAME_HOST="preview-service.onrender.com", SINGLE_GAME_SLUG="pond",
                       GAMES_BASE_DOMAIN="", GAMES_PORT="", PLATFORM_ORIGIN="https://arcade.test")
    def test_render_host_routes_one_release_and_preserves_future_preview_links(self):
        from .addresses import _origin

        self.assertEqual(parse_host("preview-service.onrender.com"), Target("pond", "published"))
        self.assertIsNone(parse_host("other.preview-service.onrender.com"))
        self.assertIsNone(parse_host("other.onrender.com"))
        self.assertEqual(_origin("pond"), "https://preview-service.onrender.com/")
        label = "pond--cp-123456abcdef"
        path = f"/waiting-for-game-host/{label}/"
        self.assertEqual(_origin(label), "https://arcade.test" + path)
        self.assertEqual(self.client.get(path).status_code, 503)
        with override_settings(GAMES_BASE_DOMAIN="games.test"):
            self.assertEqual(self.client.get(path + "?room=two").url, f"https://{label}.games.test/?room=two")
            self.assertEqual(_origin("pond"), "https://pond.games.test/")
            with override_settings(ROOT_URLCONF="config.urls_games", ALLOWED_HOSTS=[".games.test", "preview-service.onrender.com"]):
                self.assertEqual(self.client.get("/?room=two", HTTP_HOST="preview-service.onrender.com").url,
                                 "https://pond.games.test/?room=two")
                self.assertEqual(self.client.get("/", HTTP_HOST="games.test").url, "https://arcade.test/arcade")

    def test_hosts_map_to_targets(self):
        self.assertEqual(parse_host("racer.games.test"), Target("racer", "published"))
        self.assertEqual(parse_host("racer--draft-ab12cd.games.test:8001"), Target("racer", "draft", "ab12cd"))
        self.assertEqual(parse_host("my-game--cp-9f3e9f3e9f3e.games.test"), Target("my-game", "checkpoint", "9f3e9f3e9f3e"))

    def test_other_hosts_map_to_nothing(self):
        for host in ["games.test", "a.b.games.test", "racer.elsewhere.test", "racer--zip-1.games.test"]:
            self.assertIsNone(parse_host(host), host)


@games
class ServingTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner")
        service.create_project(self.owner, "Racer", slug="racer")
        service.write_file(self.owner, "racer", "index.html", "<body><h1>one</h1></body>")
        service.write_file(self.owner, "racer", "js/game.js", "let a = 1;")
        self.first = service.save_checkpoint(self.owner, "racer", "Start")["checkpoint"]["id"]
        self.draft_host = f"racer--draft-{Draft.objects.get().preview_key}.games.test"

    def get(self, host, path="/", **headers):
        return self.client.get(path, headers={"host": host, **headers})

    def test_nothing_at_the_stable_address_until_published(self):
        self.assertEqual(self.get("racer.games.test").status_code, 404)

    def test_traffic_counts_sent_files_but_skips_cached_and_head_responses(self):
        from projects.models import PublisherUsage
        service.publish_version(self.owner, "racer")
        host = "racer.games.test"
        response = self.get(host, "/js/game.js")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.get(host, "/js/game.js", **{"If-None-Match": response["ETag"]}).status_code, 304)
        self.assertEqual(self.client.head("/js/game.js", headers={"host": host}).status_code, 200)
        self.assertEqual(PublisherUsage.objects.get(owner=self.owner).traffic_bytes, len(response.content))

    def test_published_version_stays_put_while_the_draft_moves(self):
        service.publish_version(self.owner, "racer")
        service.write_file(self.owner, "racer", "index.html", "<body><h1>two</h1></body>")
        self.assertContains(self.get("racer.games.test"), "<h1>one</h1>")
        self.assertContains(self.get(self.draft_host), "<h1>two</h1>")

    def test_files_get_their_content_types(self):
        service.publish_version(self.owner, "racer")
        response = self.get("racer.games.test", "/js/game.js")
        self.assertEqual(response["Content-Type"], "text/javascript; charset=utf-8")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertEqual(self.get("racer.games.test", "/nope.js").status_code, 404)

    def test_published_files_revalidate(self):
        service.publish_version(self.owner, "racer")
        first = self.get("racer.games.test")
        again = self.get("racer.games.test", **{"If-None-Match": first["ETag"]})
        self.assertEqual(again.status_code, 304)

    def test_checkpoint_address_serves_that_checkpoint_for_good(self):
        service.write_file(self.owner, "racer", "index.html", "<body><h1>two</h1></body>")
        service.save_checkpoint(self.owner, "racer", "Second")
        response = self.get(f"racer--cp-{self.first}.games.test")
        self.assertContains(response, "<h1>one</h1>")
        self.assertEqual(response["Cache-Control"], "no-cache")
        self.assertEqual(self.get("racer--cp-000000000000.games.test").status_code, 404)

    def test_draft_pages_reload_themselves_and_are_never_cached(self):
        response = self.get(self.draft_host)
        self.assertContains(response, "_platform/draft-version")
        self.assertTrue(response.content.startswith(b"<script>"))  # before any of the game's code
        self.assertEqual(response["Cache-Control"], "no-store")
        before = self.get(self.draft_host, "/_platform/draft-version").content
        service.write_file(self.owner, "racer", "js/game.js", "let a = 2;")
        self.assertNotEqual(self.get(self.draft_host, "/_platform/draft-version").content, before)

    def test_draft_address_cannot_be_guessed_from_the_slug(self):
        self.assertEqual(self.get("racer--draft-aaaaaaaaaaaa.games.test").status_code, 404)

    def test_no_cookies_are_set(self):
        service.publish_version(self.owner, "racer")
        self.assertFalse(self.get("racer.games.test").cookies)

    def test_a_draft_page_reports_errors_for_the_agent_to_read(self):
        import json

        version = self.get(self.draft_host, "/_platform/draft-version").content.decode()
        report = lambda kind, text: self.client.post(
            "/_platform/draft-log", json.dumps({"v": version, "kind": kind, "text": text}),
            content_type="text/plain", headers={"host": self.draft_host},
        )
        self.assertEqual(report("load", "").status_code, 204)
        report("error", "speed is not defined (/js/game.js:3)")
        log = service.preview_log(self.owner, "racer")
        self.assertEqual((log["opened"], log["errors"]), (True, ["speed is not defined (/js/game.js:3)"]))

        service.write_file(self.owner, "racer", "js/game.js", "let speed = 2;")
        log = service.preview_log(self.owner, "racer")
        self.assertEqual((log["opened"], log["errors"]), (False, []))  # nobody has run the new version yet
        self.assertEqual(self.client.post("/_platform/draft-log", "{}", content_type="text/plain",
                                          headers={"host": "racer.games.test"}).status_code, 404)


class PrivatePlayTests(TestCase):
    def setUp(self):
        from django.test import Client
        from projects.models import Membership, Role

        self.owner = User.objects.create_user("owner")
        self.player = User.objects.create_user("player")
        service.create_project(self.owner, "Racer")
        project, _ = service.get_project(self.owner, "racer")
        self.member = Membership.objects.create(project=project, user=self.player, role=Role.PLAYER)
        service.write_file(self.owner, "racer", "index.html", "private track")
        sha = service.save_checkpoint(self.owner, "racer", "Track")["checkpoint"]["id"]
        service.publish_version(self.owner, "racer", listed=True)
        self.client.force_login(self.owner)
        updated = self.client.patch("/api/projects/racer", {"private": True}, content_type="application/json")
        self.assertFalse(updated.json()["listed_in_arcade"])
        self.assertEqual(self.client.get("/api/arcade").json(), [])
        self.hosts = ["racer.games.test", f"racer--cp-{sha}.games.test",
                      f"racer--draft-{Draft.objects.get().preview_key}.games.test"]
        self.browser = Client()

    def test_forwarded_game_preview_assets_and_sdk_room_calls_require_membership(self):
        with games:
            for host in self.hosts:
                navigation = self.browser.get("/?room=same", HTTP_HOST=host)
                self.assertEqual(navigation.status_code, 302)
                self.assertIn("/play-authorize?", navigation.url)
                for path in ["/_assets/asset/car.svg", "/_platform/session", "/_platform/room-ticket",
                             "/_platform/store/game", "/_platform/draft-log"]:
                    self.assertEqual(self.browser.post(path, HTTP_HOST=host).status_code, 403)
        stranger = User.objects.create_user("outsider")
        self.client.force_login(stranger)
        self.assertEqual(self.client.get(navigation.url).status_code, 403)

    def test_forwarding_callback_fails_and_revocation_ends_access(self):
        from django.test import Client
        host = self.hosts[1]
        with games:
            challenge = self.browser.get("/?room=same", HTTP_HOST=host)
        self.client.force_login(self.player)
        redirect = self.client.get(challenge.url)
        self.assertEqual(redirect.status_code, 302)
        with games:
            self.assertEqual(Client().get(redirect.url, HTTP_HOST=host).status_code, 403)
            clean = self.browser.get(redirect.url, HTTP_HOST=host)
            self.assertTrue(clean.url.endswith("/?room=same"))
            response = self.browser.get(clean.url, HTTP_HOST=host)
            self.assertContains(response, "private track")
            self.assertIn("no-store", response["Cache-Control"])
            identity = self.browser.post("/_platform/session", HTTP_HOST=host).json()
            self.assertFalse(identity["player"]["guest"])
            self.assertEqual(self.browser.get("/", HTTP_HOST=self.hosts[0]).status_code, 302)
            self.member.delete()
            blocked = self.browser.post("/_platform/room-ticket", HTTP_HOST=host,
                                        HTTP_AUTHORIZATION="Bearer " + identity["token"])
            self.assertEqual(blocked.status_code, 403)
