from django.test import TestCase

from accounts.models import User
from gitstore.store import PostgresObjectStore
from projects.models import Membership, Role

from . import service
from .service import WorkspaceError


def join(slug, user, role, **extra):
    project, _ = service.get_project(User.objects.get(username="owner"), slug)
    return Membership.objects.create(project=project, user=user, role=role, **extra)


class WorkspaceTestCase(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner")
        self.friend = User.objects.create_user("friend")
        service.create_project(self.owner, "Racer", slug="racer")

    def files(self, user):
        return {f["path"] for f in service.list_files(user, "racer")}

    def text(self, user, path):
        return service.read_file(user, "racer", path)["text"]


class DraftTests(WorkspaceTestCase):
    def test_repository_browses_shared_checkpoint_only(self):
        user = self.owner
        self.assertEqual(service.browse_source(user, "racer")["entries"], [])
        service.write_file(user, "racer", "js/game.js", "original")
        service.write_file(user, "racer", "cover.png", b"\x89PNG\x00")
        service.write_file(user, "racer", "large.js", "x" * 131073)
        service.save_checkpoint(user, "racer", "First release")
        service.write_file(user, "racer", "js/game.js", "personal draft")
        root = service.browse_source(user, "racer")
        self.assertEqual(root["checkpoint"]["message"], "First release")
        self.assertEqual([entry["name"] for entry in root["entries"]], ["js", "cover.png", "large.js"])
        self.assertEqual(service.browse_source(user, "racer", "js")["entries"][0]["bytes"], 8)
        self.assertEqual(service.browse_source(user, "racer", "js/game.js")["text"], "original")
        self.assertIn("Binary", service.browse_source(user, "racer", "cover.png")["notice"])
        self.assertIn("128 KiB", service.browse_source(user, "racer", "large.js")["notice"])
        join("racer", self.friend, Role.PLAYER)
        with self.assertRaises(WorkspaceError):
            service.browse_source(self.friend, "racer", "js/game.js")

    def test_write_read_edit_move_delete(self):
        service.write_file(self.owner, "racer", "index.html", "<h1>Racer</h1>\n")
        service.write_file(self.owner, "racer", "js/game.js", "let speed = 1;\nlet lap = 0;\n")
        self.assertEqual(self.files(self.owner), {"index.html", "js/game.js"})

        service.edit_file(self.owner, "racer", "js/game.js", "speed = 1", "speed = 2")
        self.assertEqual(self.text(self.owner, "js/game.js"), "let speed = 2;\nlet lap = 0;\n")

        part = service.read_file(self.owner, "racer", "js/game.js", start_line=2, end_line=2)
        self.assertEqual((part["text"], part["total_lines"]), ("let lap = 0;\n", 2))

        service.move_file(self.owner, "racer", "js/game.js", "src/main.js")
        service.delete_file(self.owner, "racer", "index.html")
        self.assertEqual(self.files(self.owner), {"src/main.js"})

    def test_edit_must_match_exactly_once(self):
        service.write_file(self.owner, "racer", "a.js", "x\nx\n")
        with self.assertRaisesMessage(WorkspaceError, "appears 2 times"):
            service.edit_file(self.owner, "racer", "a.js", "x", "y")
        with self.assertRaisesMessage(WorkspaceError, "was not found"):
            service.edit_file(self.owner, "racer", "a.js", "z", "y")
        service.edit_file(self.owner, "racer", "a.js", "x", "y", replace_all=True)
        self.assertEqual(self.text(self.owner, "a.js"), "y\ny\n")

    def test_search(self):
        service.write_file(self.owner, "racer", "js/game.js", "const lap = 0;\nconst speed = 3;\n")
        service.write_file(self.owner, "racer", "index.html", "<p>speed</p>\n")
        hits = service.search_files(self.owner, "racer", "speed", path="js")
        self.assertEqual(hits, [{"path": "js/game.js", "line": 2, "text": "const speed = 3;"}])
        self.assertEqual(len(service.search_files(self.owner, "racer", r"sp\w+d", regex=True)), 2)

    def test_unusable_paths_are_refused(self):
        for path in ["", "../x", "a//b", ".git/config", "a/./b"]:
            with self.assertRaises(WorkspaceError):
                service.write_file(self.owner, "racer", path, "x")
        service.write_file(self.owner, "racer", "a.js", "x")
        with self.assertRaises(WorkspaceError):
            service.write_file(self.owner, "racer", "a.js/b.js", "x")
        service.write_file(self.owner, "racer", "js/game.js", "x")
        with self.assertRaisesMessage(WorkspaceError, "is a folder"):
            service.write_file(self.owner, "racer", "js", "x")

    def test_drafts_are_personal(self):
        join("racer", self.friend, Role.CONTRIBUTOR)
        service.write_file(self.owner, "racer", "index.html", "owner")
        self.assertEqual(self.files(self.friend), set())

    def test_players_and_strangers_cannot_read_source(self):
        stranger = User.objects.create_user("stranger")
        with self.assertRaisesMessage(WorkspaceError, "no game called"):
            service.list_files(stranger, "racer")
        join("racer", self.friend, Role.PLAYER)
        with self.assertRaisesMessage(WorkspaceError, "cannot read the source"):
            service.list_files(self.friend, "racer")


class CheckpointTests(WorkspaceTestCase):
    def test_owner_checkpoints_go_into_the_game_in_order(self):
        service.write_file(self.owner, "racer", "index.html", "one")
        first = service.save_checkpoint(self.owner, "racer", "Start")
        service.write_file(self.owner, "racer", "index.html", "two")
        service.save_checkpoint(self.owner, "racer", "Second")
        self.assertTrue(first["in_game"])
        history = service.list_checkpoints(self.owner, "racer")
        self.assertEqual([c["message"] for c in history], ["Second", "Start"])
        self.assertEqual({c["where"] for c in history}, {"game"})

    def test_nothing_to_save(self):
        with self.assertRaisesMessage(WorkspaceError, "Nothing has changed"):
            service.save_checkpoint(self.owner, "racer", "Empty")

    def test_restore_puts_old_files_back_without_rewriting_history(self):
        service.write_file(self.owner, "racer", "index.html", "one")
        first = service.save_checkpoint(self.owner, "racer", "Start")["checkpoint"]["id"]
        service.write_file(self.owner, "racer", "index.html", "two")
        service.save_checkpoint(self.owner, "racer", "Second")
        service.restore_checkpoint(self.owner, "racer", first)
        self.assertEqual(self.text(self.owner, "index.html"), "one")
        service.save_checkpoint(self.owner, "racer", "Back to the start")
        self.assertEqual(len(service.list_checkpoints(self.owner, "racer")), 3)

    def test_discard_goes_back_to_the_last_checkpoint(self):
        service.write_file(self.owner, "racer", "index.html", "one")
        service.save_checkpoint(self.owner, "racer", "Start")
        service.write_file(self.owner, "racer", "index.html", "broken")
        service.write_file(self.owner, "racer", "junk.js", "x")
        service.discard_changes(self.owner, "racer")
        self.assertEqual(self.files(self.owner), {"index.html"})
        self.assertEqual(self.text(self.owner, "index.html"), "one")

    def test_untouched_draft_follows_the_game(self):
        join("racer", self.friend, Role.CONTRIBUTOR)
        self.assertEqual(self.files(self.friend), set())
        service.write_file(self.owner, "racer", "index.html", "one")
        service.save_checkpoint(self.owner, "racer", "Start")
        self.assertEqual(self.files(self.friend), {"index.html"})


class ProposalTests(WorkspaceTestCase):
    def setUp(self):
        super().setUp()
        join("racer", self.friend, Role.CONTRIBUTOR)
        service.write_file(self.owner, "racer", "index.html", "<h1>Racer</h1>\n")
        service.write_file(self.owner, "racer", "js/physics.js", "grip = 1\nmass = 2\ndrag = 3\n")
        service.save_checkpoint(self.owner, "racer", "Start")

    def propose_track(self):
        service.write_file(self.friend, "racer", "js/track.js", "curves = 4\n")
        saved = service.save_checkpoint(self.friend, "racer", "Add a track")
        self.assertFalse(saved["in_game"])
        return service.propose_change(self.friend, "racer", "A track")

    def test_contributor_checkpoints_stay_out_of_the_game_until_accepted(self):
        proposal = self.propose_track()
        self.assertEqual(self.files(self.owner), {"index.html", "js/physics.js"})
        mine = service.list_checkpoints(self.friend, "racer")
        self.assertEqual(mine[0]["where"], "yours, not in the game yet")

        result = service.accept_proposal(self.owner, "racer", proposal["id"], proposal["revision"])
        self.assertTrue(result["accepted"])
        self.assertEqual(self.files(self.owner), {"index.html", "js/physics.js", "js/track.js"})
        history = service.list_checkpoints(self.friend, "racer")
        self.assertEqual([c["message"] for c in history], ["A track", "Start"])
        self.assertEqual({c["where"] for c in history}, {"game"})
        self.assertEqual(history[0]["author"], "friend")

    def test_changes_to_different_files_merge(self):
        proposal = self.propose_track()
        service.edit_file(self.owner, "racer", "js/physics.js", "grip = 1", "grip = 9")
        service.save_checkpoint(self.owner, "racer", "More grip")
        self.assertTrue(service.accept_proposal(self.owner, "racer", proposal["id"], proposal["revision"])["accepted"])
        self.assertEqual(self.text(self.owner, "js/physics.js"), "grip = 9\nmass = 2\ndrag = 3\n")
        self.assertIn("js/track.js", self.files(self.owner))

    def test_conflict_is_handed_back_and_resolved(self):
        service.edit_file(self.friend, "racer", "js/physics.js", "grip = 1", "grip = 5")
        service.save_checkpoint(self.friend, "racer", "Grip five")
        proposal = service.propose_change(self.friend, "racer", "Grip")
        service.edit_file(self.owner, "racer", "js/physics.js", "grip = 1", "grip = 9")
        service.save_checkpoint(self.owner, "racer", "Grip nine")

        result = service.accept_proposal(self.owner, "racer", proposal["id"], proposal["revision"])
        self.assertFalse(result["accepted"])
        conflict = result["conflicts"]["files"][0]
        self.assertEqual(conflict["path"], "js/physics.js")
        self.assertIn("<<<<<<< ours\ngrip = 9\n=======\ngrip = 5\n>>>>>>> theirs", conflict["text"])
        self.assertEqual(len(service.list_checkpoints(self.owner, "racer")), 2)

        final = "grip = 7\nmass = 2\ndrag = 3\n"
        result = service.accept_proposal(self.owner, "racer", proposal["id"], proposal["revision"], {"js/physics.js": final})
        self.assertTrue(result["accepted"])
        self.assertEqual(self.text(self.owner, "js/physics.js"), final)
        self.assertEqual(self.text(self.friend, "js/physics.js"), final)

    def test_unproposed_work_survives_acceptance(self):
        proposal = self.propose_track()
        service.write_file(self.friend, "racer", "js/ghost.js", "ghost\n")
        service.accept_proposal(self.owner, "racer", proposal["id"], proposal["revision"])
        self.assertEqual(self.files(self.friend), {"index.html", "js/physics.js", "js/track.js", "js/ghost.js"})
        service.save_checkpoint(self.friend, "racer", "Ghost car")
        second = service.propose_change(self.friend, "racer", "Ghost car")
        self.assertTrue(service.accept_proposal(self.owner, "racer", second["id"], second["revision"])["accepted"])

    def test_sync_brings_the_game_into_a_contributors_draft(self):
        service.write_file(self.friend, "racer", "js/track.js", "curves = 4\n")
        service.edit_file(self.owner, "racer", "index.html", "Racer", "Racer 2")
        service.save_checkpoint(self.owner, "racer", "Rename")
        result = service.sync_draft(self.friend, "racer")
        self.assertTrue(result["changed"])
        self.assertEqual(self.text(self.friend, "index.html"), "<h1>Racer 2</h1>\n")
        service.save_checkpoint(self.friend, "racer", "Track on the new name")
        proposal = service.propose_change(self.friend, "racer", "Track")
        self.assertTrue(service.accept_proposal(self.owner, "racer", proposal["id"], proposal["revision"])["accepted"])

    def test_sync_conflict_must_be_fixed_before_saving(self):
        service.edit_file(self.friend, "racer", "js/physics.js", "grip = 1", "grip = 5")
        service.edit_file(self.owner, "racer", "js/physics.js", "grip = 1", "grip = 9")
        service.save_checkpoint(self.owner, "racer", "Grip nine")
        result = service.sync_draft(self.friend, "racer")
        self.assertEqual(result["conflicts"]["files"][0]["path"], "js/physics.js")
        with self.assertRaisesMessage(WorkspaceError, "conflict markers"):
            service.save_checkpoint(self.friend, "racer", "Grip")
        service.write_file(self.friend, "racer", "js/physics.js", "grip = 7\nmass = 2\ndrag = 3\n")
        self.assertTrue(service.save_checkpoint(self.friend, "racer", "Grip seven")["saved"])

    def test_an_unresolved_conflict_survives_a_second_sync(self):
        service.edit_file(self.friend, "racer", "js/physics.js", "grip = 1", "grip = 5")
        service.edit_file(self.owner, "racer", "js/physics.js", "grip = 1", "grip = 9")
        service.save_checkpoint(self.owner, "racer", "Grip nine")
        service.sync_draft(self.friend, "racer")  # leaves markers in physics.js
        service.write_file(self.owner, "racer", "js/menu.js", "menu\n")
        service.save_checkpoint(self.owner, "racer", "Menu")
        service.sync_draft(self.friend, "racer")  # a clean merge of something else
        with self.assertRaisesMessage(WorkspaceError, "conflict markers"):
            service.save_checkpoint(self.friend, "racer", "Grip")

    def test_being_made_an_owner_keeps_checkpoints_not_yet_in_the_game(self):
        service.write_file(self.friend, "racer", "js/track.js", "curves = 4\n")
        service.save_checkpoint(self.friend, "racer", "Add a track")
        Membership.objects.filter(user=self.friend).update(role=Role.OWNER)
        self.assertIn("js/track.js", self.files(self.friend))
        self.assertEqual(service.list_checkpoints(self.friend, "racer")[0]["where"], "yours, not in the game yet")
        service.write_file(self.friend, "racer", "js/track.js", "curves = 5\n")
        self.assertTrue(service.save_checkpoint(self.friend, "racer", "Five curves")["in_game"])
        self.assertIn("js/track.js", self.files(self.owner))
        self.assertEqual({c["where"] for c in service.list_checkpoints(self.friend, "racer")}, {"game"})

    def test_two_owners_saving_in_turn_merge(self):
        other = User.objects.create_user("other")
        join("racer", other, Role.OWNER)
        service.write_file(other, "racer", "js/sound.js", "beep\n")
        service.write_file(self.owner, "racer", "js/menu.js", "menu\n")
        service.save_checkpoint(self.owner, "racer", "Menu")
        saved = service.save_checkpoint(other, "racer", "Sound")
        self.assertTrue(saved["saved"] and saved["merged_newer_game"])
        self.assertEqual(self.files(self.owner), {"index.html", "js/physics.js", "js/menu.js", "js/sound.js"})

    def test_changes_show_what_a_draft_a_proposal_and_a_checkpoint_did(self):
        service.edit_file(self.friend, "racer", "js/physics.js", "grip = 1", "grip = 5")
        service.write_file(self.friend, "racer", "js/track.js", "curves = 4\n")
        service.delete_file(self.friend, "racer", "index.html")
        draft = service.draft_changes(self.friend, "racer")
        self.assertEqual(
            [(c["path"], c["status"]) for c in draft],
            [("index.html", "deleted"), ("js/physics.js", "changed"), ("js/track.js", "added")],
        )
        self.assertIn("-grip = 1\n+grip = 5", draft[1]["diff"])

        saved = service.save_checkpoint(self.friend, "racer", "Track")["checkpoint"]["id"]
        self.assertEqual(service.draft_changes(self.friend, "racer"), [])
        proposal = service.propose_change(self.friend, "racer", "Track")
        self.assertEqual(len(service.proposal_changes(self.owner, "racer", proposal["id"])), 3)
        self.assertEqual(len(service.checkpoint_changes(self.owner, "racer", saved)), 3)

        service.accept_proposal(self.owner, "racer", proposal["id"], proposal["revision"])
        self.assertEqual(len(service.proposal_changes(self.owner, "racer", proposal["id"])), 3)
        stranger = User.objects.create_user("stranger")
        with self.assertRaises(WorkspaceError):
            service.proposal_changes(stranger, "racer", proposal["id"])

    def test_who_may_accept(self):
        proposal = self.propose_track()
        editor = User.objects.create_user("editor")
        membership = join("racer", editor, Role.EDITOR)
        with self.assertRaisesMessage(WorkspaceError, "cannot accept proposals"):
            service.accept_proposal(editor, "racer", proposal["id"], proposal["revision"])
        with self.assertRaisesMessage(WorkspaceError, "cannot accept proposals"):
            service.accept_proposal(self.friend, "racer", proposal["id"], proposal["revision"])
        membership.can_accept_proposals = True
        membership.save()
        self.assertTrue(service.accept_proposal(editor, "racer", proposal["id"], proposal["revision"])["accepted"])

    def test_refreshing_a_proposal_requires_a_new_review(self):
        old = self.propose_track()
        service.write_file(self.friend, "racer", "js/track.js", "curves = 7")
        service.save_checkpoint(self.friend, "racer", "Longer track")
        current = service.propose_change(self.friend, "racer", "Longer track")
        self.assertEqual(old["id"], current["id"])
        stale = service.accept_proposal(self.owner, "racer", old["id"], old["revision"])
        self.assertTrue(stale["stale"])
        self.assertEqual(stale["proposal"]["revision"], current["revision"])
        self.assertIn("+curves = 7", stale["changes"][0]["diff"])
        self.assertEqual(len(service.list_checkpoints(self.owner, "racer")), 1)
        self.assertTrue(service.accept_proposal(self.owner, "racer", old["id"], current["revision"])["accepted"])

    def test_delegated_reviewer_must_offer_their_own_work(self):
        membership = Membership.objects.get(user=self.friend)
        membership.role, membership.can_accept_proposals = Role.EDITOR, True
        membership.save()
        proposal = self.propose_track()
        with self.assertRaisesMessage(WorkspaceError, "Another reviewer"):
            service.accept_proposal(self.friend, "racer", proposal["id"], proposal["revision"])
        with self.assertRaisesMessage(WorkspaceError, "cannot delete assets"):
            service.delete_asset(self.friend, "racer", "absent")
        with self.assertRaisesMessage(WorkspaceError, "cannot publish"):
            service.publish_version(self.friend, "racer")

    def test_owner_has_nothing_to_propose(self):
        with self.assertRaisesMessage(WorkspaceError, "nothing to propose"):
            service.propose_change(self.owner, "racer", "Mine")


class ProjectTests(TestCase):
    def test_generated_addresses_are_always_usable(self):
        from projects.models import validate_slug

        owner = User.objects.create_user("owner")
        for name in ["snake_v2", "Snake  --  V2!", "___", "api", "A" * 60]:
            slug = service.create_project(owner, name)["slug"]
            validate_slug(slug)
            self.assertNotIn("_", slug)

    def test_search_gives_up_on_a_runaway_pattern(self):
        owner = User.objects.create_user("owner")
        service.create_project(owner, "Racer", slug="racer")
        from unittest import mock

        service.write_file(owner, "racer", "a.txt", "aaaa\n")
        self.assertEqual(len(service.search_files(owner, "racer", "(a+)+$", regex=True)), 1)
        with mock.patch.object(service, "SEARCH_SECONDS", 0):  # as if the time allowed had already run out
            with self.assertRaisesMessage(WorkspaceError, "took too long"):
                service.search_files(owner, "racer", "(a+)+$", regex=True)


class PublishTests(WorkspaceTestCase):
    def test_publish_points_the_stable_address_at_a_checkpoint(self):
        with self.assertRaisesMessage(WorkspaceError, "no checkpoints yet"):
            service.publish_version(self.owner, "racer")
        service.write_file(self.owner, "racer", "index.html", "one")
        first = service.save_checkpoint(self.owner, "racer", "Start")["checkpoint"]["id"]
        service.write_file(self.owner, "racer", "index.html", "two")
        service.save_checkpoint(self.owner, "racer", "Second")

        result = service.publish_version(self.owner, "racer", listed=True)
        self.assertTrue(result["url"].startswith("http://racer.games.localhost"))
        project, _ = service.get_project(self.owner, "racer")
        store = PostgresObjectStore(project.id)
        self.assertEqual(store[project.published_sha.encode()].message, b"Second\n")

        service.publish_version(self.owner, "racer", checkpoint=first)
        project.refresh_from_db()
        self.assertTrue(project.published_sha.startswith(first))
        self.assertTrue(project.listed)

    def test_only_owners_publish(self):
        join("racer", self.friend, Role.EDITOR, can_accept_proposals=True)
        service.write_file(self.owner, "racer", "index.html", "one")
        service.save_checkpoint(self.owner, "racer", "Start")
        with self.assertRaisesMessage(WorkspaceError, "cannot publish"):
            service.publish_version(self.friend, "racer")
