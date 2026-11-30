import os
import shutil
import subprocess
import tempfile
import unittest

from django.test import LiveServerTestCase

from accounts.models import AccessToken, User
from projects.models import Membership, Role
from workspace import service


@unittest.skipUnless(shutil.which("git"), "needs the git program")
class GitOverHttpTests(LiveServerTestCase):
    """Drives the endpoint with the real git client."""

    def setUp(self):
        self.owner = User.objects.create_user("owner")
        self.friend = User.objects.create_user("friend")
        service.create_project(self.owner, "Racer", slug="racer")
        project, _ = service.get_project(self.owner, "racer")
        Membership.objects.create(project=project, user=self.friend, role=Role.CONTRIBUTOR)
        self.tokens = {u.username: AccessToken.issue(u, "git")[1] for u in (self.owner, self.friend)}
        self.dir = self.enterContext(tempfile.TemporaryDirectory())

    def remote(self, who, token=None):
        host = self.live_server_url.removeprefix("http://")
        return f"http://{who}:{token or self.tokens[who]}@{host}/git/racer.git"

    def git(self, *args, cwd=None, ok=True):
        env = {
            **os.environ,
            "GIT_TERMINAL_PROMPT": "0",
            "NO_PROXY": "*",
            "no_proxy": "*",
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.com",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.com",
        }
        # A large post buffer makes git send a Content-Length, which the test server needs.
        command = ["git", "-c", "credential.helper=", "-c", "http.postBuffer=20971520", *args]
        done = subprocess.run(command, cwd=cwd or self.dir, env=env, capture_output=True, text=True)
        if ok:
            self.assertEqual(done.returncode, 0, done.stderr)
        return done

    def commit(self, repo, path, content, message):
        with open(os.path.join(self.dir, repo, path), "w") as f:
            f.write(content)
        self.git("add", "-A", cwd=os.path.join(self.dir, repo))
        self.git("commit", "-q", "-m", message, cwd=os.path.join(self.dir, repo))

    def test_import_by_push_then_clone(self):
        self.git("init", "-q", "-b", "main", "existing")
        self.commit("existing", "index.html", "<h1>imported</h1>\n", "An existing game")
        self.git("push", "-q", self.remote("owner"), "main", cwd=os.path.join(self.dir, "existing"))

        history = service.list_checkpoints(self.owner, "racer")
        self.assertEqual([c["message"] for c in history], ["An existing game"])
        self.assertEqual(service.read_file(self.owner, "racer", "index.html")["text"], "<h1>imported</h1>\n")

        self.git("clone", "-q", self.remote("friend"), "copy")
        with open(os.path.join(self.dir, "copy", "index.html")) as f:
            self.assertEqual(f.read(), "<h1>imported</h1>\n")

    def test_checkpoints_made_on_the_platform_can_be_cloned(self):
        service.write_file(self.owner, "racer", "index.html", "<h1>made here</h1>\n")
        service.save_checkpoint(self.owner, "racer", "Start")
        self.git("clone", "-q", self.remote("owner"), "copy")
        log = self.git("log", "--format=%s", cwd=os.path.join(self.dir, "copy")).stdout.split("\n")
        self.assertEqual(log[0], "Start")

    def test_a_token_is_required(self):
        self.assertNotEqual(self.git("clone", "-q", self.remote("owner", "mgn_wrong"), "copy", ok=False).returncode, 0)

    def test_contributors_push_their_own_branch_but_not_the_game(self):
        service.write_file(self.owner, "racer", "index.html", "<h1>one</h1>\n")
        service.save_checkpoint(self.owner, "racer", "Start")
        self.git("clone", "-q", self.remote("friend"), "copy")
        copy = os.path.join(self.dir, "copy")
        self.commit("copy", "track.js", "curves = 4\n", "Add a track")

        refused = self.git("push", "origin", "HEAD:main", cwd=copy, ok=False)
        self.assertIn("remote rejected", refused.stderr)
        self.assertEqual(len(service.list_checkpoints(self.owner, "racer")), 1)

        self.git("push", "-q", "origin", "HEAD:refs/heads/people/friend", cwd=copy)
        self.assertEqual(service.read_file(self.friend, "racer", "track.js")["text"], "curves = 4\n")
        proposal = service.propose_change(self.friend, "racer", "A track")
        self.assertTrue(service.accept_proposal(self.owner, "racer", proposal["id"], proposal["revision"])["accepted"])

    def test_scoped_send_is_idempotent_and_reviewable_for_a_delegated_editor(self):
        from uuid import uuid4
        from workspace import transfers
        from workspace.models import Proposal

        service.write_file(self.owner, "racer", "index.html", "race")
        service.save_checkpoint(self.owner, "racer", "Start")
        Membership.objects.filter(user=self.friend).update(role=Role.EDITOR, can_accept_proposals=True)
        key = str(uuid4())
        send = transfers.prepare(self.friend, key, project="racer")
        remote = self.remote("friend", send["git_password"])
        self.git("clone", "-q", remote, "send")
        path = os.path.join(self.dir, "send")
        self.commit("send", "track.js", "race", "Track")
        self.assertNotEqual(self.git("push", "origin", "HEAD:main", cwd=path, ok=False).returncode, 0)
        self.git("push", "origin", "HEAD:" + send["ref"], cwd=path)
        sha = self.git("rev-parse", "HEAD", cwd=path).stdout.strip()
        receipt = transfers.finish(self.friend, "racer", key, sha)
        self.assertEqual(receipt["proposal"]["revision"], sha)
        self.assertEqual(receipt, transfers.prepare(self.friend, key, project="racer"))
        self.assertEqual(receipt, transfers.finish(self.friend, "racer", key, sha))
        self.assertEqual(Proposal.objects.count(), 1)
        with self.assertRaises(service.WorkspaceError):
            transfers.finish(self.friend, "racer", key, "f" * 40)

    def test_revoking_access_ends_an_outstanding_transfer(self):
        from uuid import uuid4
        from workspace import transfers
        send = transfers.prepare(self.owner, str(uuid4()), project="racer")
        self.assertIsNotNone(transfers.authenticate(send["git_password"], "racer"))
        self.owner.session_generation += 1
        self.owner.save(update_fields=["session_generation"])
        self.assertIsNone(transfers.authenticate(send["git_password"], "racer"))

    def test_concurrent_change_refuses_stale_send_and_preserves_local_commit(self):
        from uuid import uuid4
        from workspace import transfers

        key = str(uuid4())
        service.write_file(self.owner, "racer", "index.html", "one")
        service.save_checkpoint(self.owner, "racer", "Start")
        send = transfers.prepare(self.friend, key, project="racer")
        self.git("clone", "-q", self.remote("friend", send["git_password"]), "pending")
        copy = os.path.join(self.dir, "pending")
        self.commit("pending", "index.html", "friend", "Friend's version")
        sha = self.git("rev-parse", "HEAD", cwd=copy).stdout.strip()
        service.write_file(self.owner, "racer", "index.html", "owner")
        service.save_checkpoint(self.owner, "racer", "Owner's newer version")
        rejected = self.git("push", "origin", "HEAD:" + send["ref"], cwd=copy, ok=False)
        self.assertNotEqual(rejected.returncode, 0)
        with self.assertRaisesMessage(service.WorkspaceError, "Another version arrived"):
            transfers.prepare(self.friend, key, project="racer")
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=copy).stdout.strip(), sha)
        with self.assertRaises(service.WorkspaceError):
            transfers.finish(self.friend, "racer", key, sha)
        self.assertFalse(service.list_proposals(self.owner, "racer"))

    def test_the_game_only_moves_forward(self):
        service.write_file(self.owner, "racer", "index.html", "<h1>one</h1>\n")
        service.save_checkpoint(self.owner, "racer", "Start")
        self.git("init", "-q", "-b", "main", "other")
        self.commit("other", "index.html", "unrelated\n", "Unrelated history")
        refused = self.git("push", "--force", self.remote("owner"), "main", cwd=os.path.join(self.dir, "other"), ok=False)
        self.assertIn("remote rejected", refused.stderr)

    def test_a_push_that_merges_the_game_in_from_the_side_is_refused(self):
        service.write_file(self.owner, "racer", "index.html", "<h1>one</h1>\n")
        service.save_checkpoint(self.owner, "racer", "Start")
        self.git("clone", "-q", self.remote("owner"), "copy")
        copy = os.path.join(self.dir, "copy")
        service.write_file(self.owner, "racer", "menu.js", "menu\n")
        service.save_checkpoint(self.owner, "racer", "Menu, saved on the platform")
        self.commit("copy", "track.js", "curves\n", "Track, made locally")
        self.git("pull", "-q", "--no-rebase", "--no-edit", "origin", "main", cwd=copy)

        refused = self.git("push", "origin", "HEAD:main", cwd=copy, ok=False)
        self.assertIn("remote rejected", refused.stderr)
        messages = [c["message"] for c in service.list_checkpoints(self.owner, "racer")]
        self.assertEqual(messages, ["Menu, saved on the platform", "Start"])

        self.git("reset", "-q", "--hard", "HEAD~1", cwd=copy)  # back to the local commit
        self.git("pull", "-q", "--rebase", "origin", "main", cwd=copy)
        self.git("push", "-q", "origin", "HEAD:main", cwd=copy)
        self.assertEqual(len(service.list_checkpoints(self.owner, "racer")), 3)

    def test_only_git_addresses_are_served(self):
        import base64

        auth = "Basic " + base64.b64encode(f"x:{self.tokens['owner']}".encode()).decode()
        for rest in ["x/git-receive-pack", "HEAD", "objects/info/packs"]:
            response = self.client.post(f"/git/racer.git/{rest}", headers={"Authorization": auth})
            self.assertEqual(response.status_code, 404, rest)

    def test_large_files_are_refused_and_the_game_is_left_alone(self):
        self.git("init", "-q", "-b", "main", "big")
        with open(os.path.join(self.dir, "big", "video.bin"), "wb") as f:
            f.write(os.urandom(6 * 1024 * 1024))
        self.commit("big", "index.html", "<h1>big</h1>\n", "Too big")
        refused = self.git("push", self.remote("owner"), "main", cwd=os.path.join(self.dir, "big"), ok=False)
        self.assertIn("over the 5242880 byte limit", refused.stderr)
        self.assertEqual(service.list_checkpoints(self.owner, "racer"), [])


class GarbageCollectionTests(LiveServerTestCase):
    def test_only_objects_nothing_refers_to_are_removed(self):
        from io import StringIO

        from django.core.management import call_command

        from .models import GitObject

        owner = User.objects.create_user("owner")
        service.create_project(owner, "Racer", slug="racer")
        service.write_file(owner, "racer", "index.html", "one")
        service.save_checkpoint(owner, "racer", "Start")
        for n in range(5):
            service.write_file(owner, "racer", "index.html", f"draft {n}")  # each replaces the last
        before = GitObject.objects.count()

        out = StringIO()
        call_command("gitgc", "--grace-hours=0", stdout=out)
        self.assertIn("Would delete 8 objects", out.getvalue())
        self.assertEqual(GitObject.objects.count(), before)

        call_command("gitgc", "--delete", "--grace-hours=0", stdout=StringIO())
        self.assertEqual(GitObject.objects.count(), before - 8)
        self.assertEqual(service.read_file(owner, "racer", "index.html")["text"], "draft 4")
        self.assertEqual(len(service.list_checkpoints(owner, "racer")), 1)
        call_command("gitgc", "--delete", stdout=out)  # with the default grace period nothing recent goes
