from django.test import Client, TestCase, override_settings

from accounts.models import User
from projects.models import Membership
from workspace import service


class ApiTestCase(TestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()  # throttle counts are kept in the cache

    def client_for(self, username=None):
        client = Client(enforce_csrf_checks=True)
        client.get("/api/me")
        client.token = client.cookies["csrftoken"].value
        if username:
            User.objects.create_user(username, password="correct-horse-battery")
            self.send(client.post, client, "/api/login", {"username": username, "password": "correct-horse-battery"})
            client.token = client.cookies["csrftoken"].value
        return client

    def send(self, method, client, path, data=None):
        return method(path, data or {}, content_type="application/json", headers={"X-CSRFToken": client.token})


class AccountApiTests(ApiTestCase):
    def test_sign_up_sign_out_sign_in(self):
        client = self.client_for()
        created = self.send(client.post, client, "/api/signup", {"email": "Ada@Example.com", "username": "ada", "password": "correct-horse-battery"})
        self.assertEqual(created.json()["user"], {"username": "ada", "email": "ada@example.com", "is_staff": False})
        client.token = client.cookies["csrftoken"].value
        self.send(client.post, client, "/api/logout")
        self.assertIsNone(client.get("/api/me").json()["user"])

    def test_forms_refuse_requests_without_the_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        response = client.post("/api/login", {"username": "a", "password": "b"}, content_type="application/json")
        self.assertEqual(response.status_code, 403)

    def test_open_signup_requires_a_unique_email(self):
        client = self.client_for()
        body = {"username": "ada", "password": "correct-horse-battery"}
        for invalid in ("", "not-an-address"):
            self.assertEqual(self.send(client.post, client, "/api/signup", {**body, "email": invalid}).status_code, 400)
        self.assertEqual(self.send(client.post, client, "/api/signup", {**body, "email": "ADA@example.com"}).status_code, 201)
        other = self.client_for()
        self.assertEqual(self.send(other.post, other, "/api/signup", {**body, "username": "other", "email": "ada@EXAMPLE.com"}).status_code, 400)
        self.assertEqual(self.send(other.post, other, "/api/login", {**body, "username": "ADA@Example.com"}).status_code, 200)

    def test_tokens_are_shown_once_and_can_be_revoked(self):
        client = self.client_for("ada")
        created = self.send(client.post, client, "/api/tokens", {"name": "Laptop"}).json()
        self.assertTrue(created["token"].startswith("mgn_"))
        listed = client.get("/api/tokens").json()
        self.assertEqual([t["name"] for t in listed], ["Laptop"])
        self.assertNotIn("token", listed[0])
        self.send(client.delete, client, f"/api/tokens/{created['id']}")
        self.assertEqual(client.get("/api/tokens").json(), [])

    def test_repeated_sign_in_attempts_are_slowed(self):
        client = self.client_for()
        codes = [
            self.send(client.post, client, "/api/login", {"username": "ada", "password": f"guess-{n}"}).status_code
            for n in range(22)
        ]
        self.assertEqual(codes[:20], [400] * 20)
        self.assertEqual(codes[-1], 429)

    def test_change_password(self):
        client = self.client_for("ada")
        wrong = self.send(client.post, client, "/api/password", {"current": "nope", "new": "another-good-phrase"})
        self.assertEqual(wrong.status_code, 400)
        weak = self.send(client.post, client, "/api/password", {"current": "correct-horse-battery", "new": "123"})
        self.assertEqual(weak.status_code, 400)
        done = self.send(client.post, client, "/api/password", {"current": "correct-horse-battery", "new": "another-good-phrase"})
        self.assertEqual(done.status_code, 200)
        self.assertEqual(client.get("/api/me").json()["user"]["username"], "ada")  # still signed in
        self.assertTrue(User.objects.get(username="ada").check_password("another-good-phrase"))

    def test_a_body_that_is_not_an_object_is_refused(self):
        client = self.client_for("ada")
        for body in ([1, 2], "text", 5):
            self.assertEqual(self.send(client.post, client, "/api/projects", body).status_code, 400)
        made = self.send(client.post, client, "/api/projects", {"name": 12345, "slug": 678})
        self.assertEqual((made.status_code, made.json()["slug"]), (201, "678"))

    def test_signed_out_requests_are_refused(self):
        self.assertEqual(Client().get("/api/projects").status_code, 403)


class ProjectApiTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.owner = self.client_for("owner")
        self.send(self.owner.post, self.owner, "/api/projects", {"name": "Racer", "slug": "racer"})

    def invite(self, role):
        detail = self.send(self.owner.post, self.owner, "/api/projects/racer/invites", {"role": role}).json()
        return detail["invites"][0]["code"]

    def test_project_invitation_signs_up_one_friend_in_the_promised_role(self):
        code = self.invite("player")
        client = self.client_for()
        data = {"username": "invited", "email": "invited@example.com", "password": "correct-horse-battery", "invite": code}
        created = self.send(client.post, client, "/api/signup", data)
        self.assertEqual(created.status_code, 201)
        self.assertEqual(client.get("/api/projects/racer").json()["role"], "player")
        self.assertEqual(client.get(f"/api/invites/{code}").json(), {"joined": "racer"})
        stranger = self.client_for()
        self.assertEqual(self.send(stranger.post, stranger, "/api/signup", {**data, "username": "later", "email": "later@example.com"}).status_code, 400)
        self.assertFalse(User.objects.filter(username="later").exists())

    def test_demotion_permanently_withdraws_existing_invites(self):
        code = self.invite("owner")
        member = Membership.objects.get(project__slug="racer", user__username="owner")
        member.role = "contributor"
        member.save()
        member.role = "owner"
        member.save()
        self.assertEqual(self.client.get(f"/api/invites/{code}").status_code, 400)

    def test_deleted_address_cannot_be_reassigned(self):
        owner = User.objects.get(username="owner")
        service.delete_project(owner, "racer")
        with self.assertRaisesMessage(service.WorkspaceError, "taken"):
            service.create_project(owner, "Another game", slug="racer")
        self.assertEqual(service.create_project(owner, "Racer")["slug"], "racer-2")

    def test_invite_link_adds_a_member_once(self):
        code = self.invite("contributor")
        friend = self.client_for("friend")
        self.assertEqual(friend.get(f"/api/invites/{code}").json()["game"], "Racer")
        self.assertEqual(self.send(friend.post, friend, f"/api/invites/{code}").json(), {"slug": "racer"})
        detail = friend.get("/api/projects/racer").json()
        self.assertEqual(detail["role"], "contributor")
        self.assertNotIn("invites", detail)

        other = self.client_for("other")
        self.assertEqual(self.send(other.post, other, f"/api/invites/{code}").status_code, 400)
        self.assertEqual(other.get("/api/projects/racer").status_code, 400)

    def test_playable_starter_and_creator_page_visibility(self):
        response = self.send(self.owner.post, self.owner, "/api/projects", {"name": "Coast", "starter": "puffin"})
        self.assertEqual(response.status_code, 201)
        url = "/api/projects/coast"
        page = "/api/arcade/coast"
        visitor = Client()
        self.assertEqual(visitor.get(page).status_code, 404)
        self.assertEqual(len(self.owner.get(url).json()["checkpoints"]), 1)
        self.send(self.owner.patch, self.owner, url, {"about": "A coastal run."})
        self.send(self.owner.post, self.owner, url + "/publish")
        self.assertEqual(visitor.get("/api/arcade").json(), [])
        self.assertEqual(visitor.get(page).json()["about"], "A coastal run.")
        self.assertNotIn("members", visitor.get(page).json())
        self.send(self.owner.patch, self.owner, url, {"listed": True})
        self.assertEqual(visitor.get("/api/arcade").json()[0]["slug"], "coast")
        self.send(self.owner.patch, self.owner, url, {"private": True})
        self.assertEqual(visitor.get(page).status_code, 404)
        self.assertEqual(visitor.get("/api/arcade").json(), [])

    def test_players_see_the_game_but_not_its_history(self):
        code = self.invite("player")
        player = self.client_for("player")
        self.send(player.post, player, f"/api/invites/{code}")
        detail = player.get("/api/projects/racer").json()
        self.assertNotIn("checkpoints", detail)
        self.assertNotIn("git_url", detail)

    def test_accept_from_the_page_and_publish(self):
        code = self.invite("contributor")
        friend_client = self.client_for("friend")
        self.send(friend_client.post, friend_client, f"/api/invites/{code}")
        owner, friend = User.objects.get(username="owner"), User.objects.get(username="friend")
        service.write_file(owner, "racer", "index.html", "one\n")
        service.save_checkpoint(owner, "racer", "Start")
        service.write_file(friend, "racer", "track.js", "curves\n")
        service.save_checkpoint(friend, "racer", "Track")
        proposal = service.propose_change(friend, "racer", "A track")

        refused = self.send(friend_client.post, friend_client, f"/api/projects/racer/proposals/{proposal['id']}/accept", {"revision": proposal["revision"]})
        self.assertEqual(refused.status_code, 400)
        accept_url = f"/api/projects/racer/proposals/{proposal['id']}/accept"
        self.assertEqual(self.send(self.owner.post, self.owner, accept_url, {}).status_code, 400)
        service.write_file(friend, "racer", "track.js", "more curves")
        service.save_checkpoint(friend, "racer", "Updated track")
        current = service.propose_change(friend, "racer", "Updated track")
        stale = self.send(self.owner.post, self.owner, accept_url, {"revision": proposal["revision"]})
        self.assertEqual(stale.status_code, 409)
        self.assertIn("+more curves", stale.json()["changes"][0]["diff"])
        detail = self.send(self.owner.post, self.owner, accept_url, {"revision": current["revision"]}).json()
        self.assertEqual(detail["proposals"][0]["status"], "accepted")
        self.assertEqual([c["message"] for c in detail["checkpoints"]], ["Updated track", "Start"])

        detail = self.send(self.owner.post, self.owner, "/api/projects/racer/publish", {"listed": True}).json()
        self.assertTrue(detail["published_url"].startswith("http://racer."))
        arcade = Client().get("/api/arcade").json()
        self.assertEqual([(g["slug"], g["made_by"]) for g in arcade], [("racer", ["owner"])])

    def test_only_an_owner_deletes_a_game_and_everything_goes_with_it(self):
        from gitstore.models import GitObject

        code = self.invite("editor")
        editor = self.client_for("editor")
        self.send(editor.post, editor, f"/api/invites/{code}")
        owner = User.objects.get(username="owner")
        service.write_file(owner, "racer", "index.html", "one")
        service.save_checkpoint(owner, "racer", "Start")
        self.assertEqual(self.send(editor.delete, editor, "/api/projects/racer").status_code, 400)
        self.assertEqual(self.send(self.owner.delete, self.owner, "/api/projects/racer").status_code, 204)
        self.assertEqual(GitObject.objects.count(), 0)
        self.assertEqual(self.owner.get("/api/projects").json(), [])

    def test_owner_edits_name_and_description(self):
        detail = self.send(self.owner.patch, self.owner, "/api/projects/racer", {"name": "Racer 2", "description": "Faster"}).json()
        self.assertEqual((detail["name"], detail["description"]), ("Racer 2", "Faster"))

    def test_a_game_keeps_at_least_one_owner(self):
        owner = User.objects.get(username="owner")
        response = self.send(self.owner.patch, self.owner, f"/api/projects/racer/members/{owner.pk}", {"role": "editor"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.send(self.owner.delete, self.owner, f"/api/projects/racer/members/{owner.pk}").status_code, 400)


class AssetTests(TestCase):
    def setUp(self):
        import shutil
        import tempfile

        self.owner = User.objects.create_user("owner")
        service.create_project(self.owner, "Racer", slug="racer")
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        from pathlib import Path

        self.settings_override = override_settings(ASSET_ROOT=Path(root))
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)

    def test_upload_then_serve_from_the_games_address(self):
        data = b"\x89PNG fake image bytes"
        upload = service.create_asset_upload(self.owner, "racer", "art/car one.png", len(data))
        self.assertEqual((upload["name"], upload["content_type"]), ("car-one.png", "image/png"))
        path = upload["upload_url"].removeprefix("http://localhost:8000")

        self.assertEqual(self.client.put(path, b"short", content_type="image/png").status_code, 400)
        self.assertEqual(self.client.put(path, data, content_type="image/png").json(), {"path": upload["path"]})
        service.write_file(self.owner, "racer", "index.html", "<title>Racer</title>")
        service.save_checkpoint(self.owner, "racer", "Add car art")
        service.publish_version(self.owner, "racer")

        with override_settings(ROOT_URLCONF="config.urls_games", ALLOWED_HOSTS=[".games.test"], GAMES_BASE_DOMAIN="games.test"):
            served = self.client.get(upload["path"], headers={"host": "racer.games.test"})
            self.assertEqual(b"".join(served.streaming_content), data)
            self.assertEqual(served["Content-Type"], "image/png")
            other = self.client.get(upload["path"], headers={"host": "other.games.test"})
            self.assertEqual(other.status_code, 404)
        self.assertEqual(service.list_assets(self.owner, "racer")[0]["path"], upload["path"])

    def test_delete_removes_the_file(self):
        from projects import assets
        from projects.models import Asset

        upload = service.create_asset_upload(self.owner, "racer", "car.png", 4)
        self.client.put(upload["upload_url"].removeprefix("http://localhost:8000"), b"abcd", content_type="image/png")
        path = assets.local_path(Asset.objects.get())
        self.assertTrue(path.is_file())
        friend = User.objects.create_user("friend")
        project, _ = service.get_project(self.owner, "racer")
        Membership.objects.create(project=project, user=friend, role="contributor")
        with self.assertRaisesMessage(service.WorkspaceError, "cannot delete assets"):
            service.delete_asset(friend, "racer", upload["id"])
        service.delete_asset(self.owner, "racer", upload["id"])
        self.assertFalse(path.exists())
        self.assertEqual(service.list_assets(self.owner, "racer"), [])

    def test_size_is_required_and_capped(self):
        for size in (0, -1, "big", 26 * 1024 * 1024):
            with self.assertRaises(service.WorkspaceError):
                service.create_asset_upload(self.owner, "racer", "car.glb", size)

    @override_settings(
        R2_BUCKET="games", R2_ACCESS_KEY_ID="key", R2_SECRET_ACCESS_KEY="secret",
        R2_ENDPOINT_URL="https://account.r2.cloudflarestorage.com", R2_PUBLIC_URL="",
    )
    def test_r2_accepts_signed_uploads_and_serves_only_scanned_bytes(self):
        from io import BytesIO
        from unittest.mock import patch
        from projects import assets
        from projects.models import Asset

        data = b"playable car model"
        upload = service.create_asset_upload(self.owner, "racer", "car.glb", len(data))
        self.assertTrue(upload["upload_url"].startswith("https://account.r2.cloudflarestorage.com/games/games/"))
        self.assertIn("X-Amz-Signature=", upload["upload_url"])
        self.assertIn("content-length", upload["upload_url"])
        key = assets.key(Asset.objects.get())
        objects = {key: data}
        with patch("projects.assets._client") as client:
            client.return_value.get_object.side_effect = lambda *, Bucket, Key: {"Body": BytesIO(objects[Key])}
            client.return_value.put_object.side_effect = lambda *, Bucket, Key, Body: objects.update({Key: Body})
            service.write_file(self.owner, "racer", "index.html", "<title>Racer</title>")
            service.save_checkpoint(self.owner, "racer", "Add model")
            service.publish_version(self.owner, "racer")
            # Reusing an unexpired signed PUT cannot change the approved release.
            objects[key] = b"replacement object"
            with override_settings(ROOT_URLCONF="config.urls_games", ALLOWED_HOSTS=[".games.test"], GAMES_BASE_DOMAIN="games.test"):
                served = self.client.get(upload["path"], headers={"host": "racer.games.test"})
                self.assertEqual(served.status_code, 200)
                self.assertEqual(b"".join(served.streaming_content), data)


class RoomLinkTests(TestCase):
    def test_room_link_uses_the_published_game_or_a_checkpoint(self):
        owner = User.objects.create_user("owner")
        service.create_project(owner, "Racer", slug="racer")
        with self.assertRaisesMessage(service.WorkspaceError, "no checkpoints yet"):
            service.create_room(owner, "racer")
        service.write_file(owner, "racer", "index.html", "one")
        first = service.save_checkpoint(owner, "racer", "Start")["checkpoint"]["id"]
        room = service.create_room(owner, "racer")
        self.assertEqual(room["url"], f"http://racer--cp-{first}.games.localhost:8001/?room={room['room']}")
        service.publish_version(owner, "racer")
        self.assertTrue(service.create_room(owner, "racer")["url"].startswith("http://racer.games.localhost:8001/?room="))


class ForkTests(TestCase):
    def test_play_invitation_does_not_allow_forking_private_source(self):
        from projects.models import Project, Role
        owner, friend = User.objects.create_user("owner"), User.objects.create_user("friend")
        service.create_project(owner, "Racer", private=True)
        game = Project.objects.get(slug="racer")
        game.allow_forks = True
        game.save(update_fields=["allow_forks"])
        member = Membership.objects.create(project=game, user=friend, role=Role.PLAYER)
        service.write_file(owner, "racer", "index.html", "race")
        service.save_checkpoint(owner, "racer", "Track")
        with self.assertRaisesMessage(service.WorkspaceError, "not available"):
            service.fork_project(friend, "racer", "Mine")
        member.role = Role.CONTRIBUTOR
        member.save()
        fork = service.fork_project(friend, "racer", "Mine")
        new = Project.objects.get(slug=fork["slug"])
        self.assertTrue(new.private)
        self.assertFalse(new.allow_forks)
        self.assertEqual(new.memberships.get().user, friend)


    def test_opt_in_fork_copies_published_snapshot_assets_and_credit(self):
        import tempfile
        from pathlib import Path
        from projects import assets
        from projects.models import Project
        from gamedata.models import Player

        owner, remixer = User.objects.create_user("owner"), User.objects.create_user("remixer")
        service.create_project(owner, "Racer")
        game = Project.objects.get(slug="racer")
        with tempfile.TemporaryDirectory() as tmp, override_settings(ASSET_ROOT=Path(tmp)):
            service.create_asset_upload(owner, "racer", "wheel.svg", 3)
            asset = game.assets.get()
            image = assets.local_path(asset)
            image.parent.mkdir(parents=True)
            image.write_bytes(b"svg")
            service.write_file(owner, "racer", "index.html", asset.path)
            service.save_checkpoint(owner, "racer", "First")
            service.publish_version(owner, "racer")
            Player.objects.create(project=game, user=owner, name="Racer")
            service.write_file(owner, "racer", "index.html", "unreleased change")
            service.save_checkpoint(owner, "racer", "Next")
            with self.assertRaisesMessage(service.WorkspaceError, "not available"):
                service.fork_project(remixer, "racer", "Mine")
            game.allow_forks = True
            game.save(update_fields=["allow_forks"])
            # A scheduled rescan must still use only the original approved bytes.
            from serving.models import BuildReview
            project = Project.objects.get(slug="racer")
            BuildReview.objects.filter(project=project, revision=project.published_sha).update(status="pending")
            image.write_bytes(b"new")
            service.create_asset_upload(owner, "racer", "new.svg", 3)
            fork = service.fork_project(remixer, "racer", "Mine")
            copy, membership = service.get_project(remixer, fork["slug"])
            self.assertEqual(membership.role, "owner")
            self.assertFalse(copy.published_sha)
            self.assertEqual(len(service.list_checkpoints(remixer, copy.slug)), 1)
            self.assertEqual(service.read_file(remixer, copy.slug, "index.html")["text"], asset.path)
            self.assertIn("by owner", copy.fork_credit)
            self.assertFalse(Player.objects.filter(project=copy).exists())
            self.assertNotEqual(service.create_room(remixer, copy.slug)["url"].split("?")[0],
                                service.create_room(owner, "racer")["url"].split("?")[0])
            service.delete_project(owner, "racer")
            self.assertEqual(assets.local_path(copy.assets.get()).read_bytes(), b"svg")
            self.assertEqual(copy.assets.get().path, asset.path)
