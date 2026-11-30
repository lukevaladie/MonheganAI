from io import BytesIO
import json
import subprocess
from shutil import copyfile
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from unittest.mock import patch
from zipfile import ZipFile

from django.test import TestCase, override_settings

from accounts.models import User
from projects.models import Membership
from serving.jobs import revision_status
from serving.models import BuildReview
from workspace import service
from .exports import download_details
from . import desktop


class PortableGameTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("skater")
        service.create_project(self.owner, "Ice", slug="ice")
        self.project, _ = service.get_project(self.owner, "ice")
        self.client.force_login(self.owner)

    def save(self, description):
        short = service.save_checkpoint(self.owner, "ice", description)["checkpoint"]["id"]
        return service.resolve_checkpoint(self.project, short)

    def test_download_is_pinned_and_an_agent_grant_rechecks_ownership(self):
        with TemporaryDirectory() as tmp, override_settings(ASSET_ROOT=Path(tmp)):
            asset = service.create_asset_upload(self.owner, "ice", "art.png", 4)
            upload = self.client.put(urlsplit(asset["upload_url"]).path, b"abcd", content_type="image/png")
            self.assertEqual(upload.status_code, 200)
            service.write_file(self.owner, "ice", "index.html", "<h1>First ice</h1>")
            sha = self.save("First")
            self.assertEqual(revision_status(self.project, sha)["status"], "approved")
            details = download_details(self.owner, "ice", sha)
            path = f"/api/projects/ice/export/{sha}"
            service.write_file(self.owner, "ice", "index.html", "<h1>Second ice</h1>")
            self.save("Second")
            self.client.logout()
            self.assertEqual(self.client.get(path).status_code,403)
            response = self.client.get(path,headers=details["headers"])
            self.assertEqual(response.status_code,200)
            with ZipFile(BytesIO(b"".join(response.streaming_content))) as archive:
                self.assertEqual(archive.read("public/index.html"),b"<h1>First ice</h1>")
                self.assertEqual(archive.read("public" + asset["path"]),b"abcd")
                self.assertIn("runtime/standalone.mjs",archive.namelist())
                self.assertIn("package-lock.json",archive.namelist())
            BuildReview.objects.filter(project=self.project,revision=sha).update(disabled=True)
            self.assertEqual(self.client.get(path,headers=details["headers"]).status_code,403)
            Membership.objects.filter(user=self.owner,project=self.project).update(role="contributor")
            self.assertGreaterEqual(self.client.get(path,headers=details["headers"]).status_code,400)

    def test_private_handoff_restores_history_and_scopes_the_grant(self):
        from .source_handoff import handoff
        service.write_file(self.owner, "ice", "index.html", "<h1>Rink</h1>")
        first = self.save("First rink")
        service.write_file(self.owner, "ice", "index.html", "<h1>New rink</h1>")
        latest = self.save("New rink")
        source = dict(repository="https://example.org/rink.git", commit=first, instructions="Copy index.html.")
        handoff(self.owner, "ice", first, source)
        grant = download_details(self.owner, "ice", first, handoff=True)
        path = urlsplit(grant["url"]).path
        self.client.logout()
        self.assertEqual(self.client.get(path).status_code, 403)
        regular = download_details(self.owner, "ice", first)
        self.assertEqual(self.client.get(path, headers=regular["headers"]).status_code, 403)
        self.assertEqual(self.client.get(urlsplit(regular["url"]).path, headers=grant["headers"]).status_code, 403)
        result = self.client.get(path, headers=grant["headers"])
        self.assertEqual(result.status_code, 200)
        with ZipFile(BytesIO(b"".join(result.streaming_content))) as backup, TemporaryDirectory() as tmp:
            record = json.loads(backup.read("project.json"))
            self.assertEqual(record["editable_source"], source)
            with ZipFile(BytesIO(backup.read("game.zip"))) as game:
                self.assertEqual(game.read("public/index.html"), b"<h1>Rink</h1>")
                self.assertNotIn("project.json", game.namelist())
            backup.extract("history.bundle", tmp)
            subprocess.run(["git", "clone", "--quiet", "history.bundle", "restored"], cwd=tmp, check=True)
            restored = Path(tmp) / "restored"
            self.assertEqual(subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=restored).decode().strip(), latest)
            self.assertEqual(subprocess.check_output(["git", "show", record["checkpoint_tag"] + ":index.html"],
                                                      cwd=restored), b"<h1>Rink</h1>")
        Membership.objects.filter(user=self.owner, project=self.project).update(role="contributor")
        self.assertGreaterEqual(self.client.get(path, headers=grant["headers"]).status_code, 400)

    def test_revoking_access_ends_outstanding_downloads(self):
        service.write_file(self.owner, "ice", "index.html", "Rink")
        sha = self.save("First")
        details = download_details(self.owner, "ice", sha)
        self.owner.session_generation += 1
        self.owner.save(update_fields=["session_generation"])
        self.client.logout()
        self.assertEqual(self.client.get(urlsplit(details["url"]).path, headers=details["headers"]).status_code, 403)

    def test_invalid_match_rules_block_release_and_export(self):
        service.write_file(self.owner, "ice", "index.html", "<h1>Play</h1>")
        initial = self.save("Playable")
        service.publish_version(self.owner,"ice",initial)
        service.write_file(self.owner,"ice","server/rules.json",'{"version":23}')
        revision = self.save("Invalid rule version")
        result = revision_status(self.project, revision)
        self.assertEqual(result["status"], "flagged")
        self.assertIn("server/rules.json", result["detail"])
        self.assertEqual(self.client.get(f"/api/projects/ice/export/{revision}").status_code,403)
        self.project.refresh_from_db()
        self.assertEqual(self.project.published_sha, initial)

    def test_desktop_zip_is_bound_to_the_selected_checkpoint_and_service(self):
        service.write_file(self.owner, "ice", "index.html", "<h1>Home rink</h1>")
        sha = self.save("Windows build")
        self.assertEqual(revision_status(self.project, sha)["status"], "approved")
        grant = download_details(self.owner, "ice", sha, desktop=True, online_origin="https://game.example.org/")
        path = urlsplit(grant["url"]).path
        self.client.logout()
        self.assertEqual(self.client.get(path).status_code, 403)
        self.assertEqual(self.client.get(path, {"service":"https://other.example.org"}, headers=grant["headers"]).status_code, 403)
        self.assertEqual(self.client.get(path.replace("/desktop/", "/export/"),headers=grant["headers"]).status_code, 403)
        with TemporaryDirectory() as tmp:
            shell = Path(tmp)
            (shell / ".cache").mkdir()
            for name in ("main.cjs", "DESKTOP.md"):
                copyfile(desktop.ROOT / name, shell / name)
            with ZipFile(shell / ".cache/windows-x64.zip", "w") as base:
                base.writestr("Game.exe", b"unit test runtime")
            with patch.object(desktop, "ROOT", shell):
                result = self.client.get(path, {"service":"https://game.example.org"}, headers=grant["headers"])
                self.assertEqual(result.status_code, 200)
                with ZipFile(BytesIO(b"".join(result.streaming_content))) as build:
                    self.assertEqual(build.read("resources/app/public/index.html"), b"<h1>Home rink</h1>")
                    self.assertEqual(json.loads(build.read("resources/app/package.json"))["main"],"main.cjs")
                    game = json.loads(build.read("resources/app/game.json"))
                    self.assertEqual((game["revision"], game["onlineOrigin"]), (sha, "https://game.example.org"))
                BuildReview.objects.filter(project=self.project, revision=sha).update(disabled=True)
                self.assertEqual(self.client.get(path, {"service":"https://game.example.org"},
                                                 headers=grant["headers"]).status_code, 403)

    def test_online_service_must_be_a_credential_free_https_origin(self):
        for value in ("http://game.example.org", "https://player@game.example.org", "https://game.example.org/play",
                      "https://game.example.org#room", "https://game.example.org:99999"):
            with self.assertRaises(service.WorkspaceError):
                desktop.game_origin(value)
