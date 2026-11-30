"""Guests need no account, so what they can save is bounded at every level."""
from unittest.mock import patch

from django.core.cache import cache
from django.test import override_settings

from . import views
from .models import StoreEntry
from .tests import GameDataTestCase


class StoreLimitTests(GameDataTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()

    def put(self, token, key, value, scope="player"):
        return self.call("put", f"/_platform/store/{scope}/{key}", token=token, body={"value": value})

    def test_each_save_records_its_size(self):
        token = self.session()["token"]
        self.assertEqual(self.put(token, "progress", "x" * 100).status_code, 200)
        self.assertGreaterEqual(StoreEntry.objects.get().size, 100)

    @override_settings(STORE_PLAYER_BYTES=5000)
    def test_one_player_cannot_exceed_their_allowance_but_can_always_shrink(self):
        token = self.session()["token"]
        self.assertEqual(self.put(token, "a", "x" * 3000).status_code, 200)
        self.assertEqual(self.put(token, "b", "x" * 3000).status_code, 413)
        self.assertEqual(self.put(token, "a", "x" * 4000).status_code, 200)   # growing within the allowance
        self.assertEqual(self.put(token, "a", "x" * 10).status_code, 200)     # replacing with less always works
        self.assertEqual(self.put(token, "b", "x" * 3000).status_code, 200)
        # Another guest has their own allowance.
        self.assertEqual(self.put(self.session()["token"], "a", "x" * 3000).status_code, 200)

    @override_settings(STORE_SHARED_BYTES=5000)
    def test_the_shared_store_has_its_own_allowance(self):
        token = self.session()["token"]
        self.assertEqual(self.put(token, "board", "x" * 4000, scope="game").status_code, 200)
        self.assertEqual(self.put(token, "extra", "x" * 4000, scope="game").status_code, 413)

    @override_settings(STORE_GAME_BYTES=7000)
    def test_a_game_cannot_grow_without_end_through_new_guests(self):
        answers = [self.put(self.session()["token"], "save", "x" * 3000).status_code for _ in range(4)]
        self.assertEqual(answers, [200, 200, 413, 413])

    def test_one_address_cannot_mint_savers_or_writes_without_end(self):
        with patch.object(views, "NEW_GUESTS_PER_ADDRESS", (3, 3600)):
            answers = [self.put(self.session()["token"], "save", 1).status_code for _ in range(5)]
            self.assertEqual(answers, [200, 200, 200, 429, 429])
        cache.clear()
        token = self.session()["token"]
        with patch.object(views, "WRITES_PER_ADDRESS", (4, 60)):
            answers = [self.put(token, "save", n).status_code for n in range(6)]
            self.assertEqual(answers, [200, 200, 200, 200, 429, 429])

    @override_settings(DATABASE_STORAGE_BYTES=1)
    def test_saves_pause_when_the_shared_database_is_nearly_full(self):
        self.assertEqual(self.put(self.session()["token"], "save", "x" * 100).status_code, 413)
