"""Guests need no account, so what they can save is bounded at every level."""
import time
from concurrent.futures import Future, ThreadPoolExecutor
from unittest.mock import patch

from django.core.cache import cache
from django.db import connection, connections, transaction
from django.test import Client, TransactionTestCase, override_settings

from . import views
from .models import StoreEntry
from .tests import GameDataFixture, GameDataTestCase, games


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

    @override_settings(STORE_GAME_BYTES=150)
    def test_shrink_null_and_delete_release_capacity_immediately(self):
        token = self.session()["token"]
        for method in ("shrink", "null", "delete"):
            with self.subTest(method=method):
                self.assertEqual(self.put(token, "live", "x" * 110).status_code, 200)
                if method == "delete":
                    self.call("delete", "/_platform/store/player/live", token=token)
                else:
                    self.put(token, "live", "a" if method == "shrink" else None)
                self.assertEqual(self.put(token, "other", "y" * 110, scope="game").status_code, 200)
                self.call("delete", "/_platform/store/game/other", token=token)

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


@games
class ConcurrentStoreTests(GameDataFixture, TransactionTestCase):
    def overlapping_saves(self, first_scope, second_scope):
        token = self.session()["token"]
        headers = {"host": self.live, "Authorization": f"Bearer {token}"}
        writer_pid = Future()

        def second_write():
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    writer_pid.set_result(cursor.fetchone()[0])
                return Client().put(f"/_platform/store/{second_scope}/b", {"value": "y" * 80},
                                    content_type="application/json", headers=headers).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic(), connection.cursor() as cursor:
                first = self.client.put(f"/_platform/store/{first_scope}/a", {"value": "x" * 80},
                                        content_type="application/json", headers=headers)
                self.assertEqual(first.status_code, 200)
                second = pool.submit(second_write)
                pid = writer_pid.result(timeout=10)
                # Keep the first transaction open until the second has either waited on it or finished.
                deadline = time.monotonic() + 10
                while not second.done():
                    cursor.execute("SELECT pg_backend_pid() = ANY(pg_blocking_pids(%s))", [pid])
                    if cursor.fetchone()[0]:
                        break
                    self.assertLess(time.monotonic(), deadline, "Second save never reached the first transaction")
                    time.sleep(.01)
            status = second.result(timeout=10)
        self.assertEqual(list(StoreEntry.objects.values_list("key", flat=True)), ["a"])
        return status

    @override_settings(STORE_SHARED_BYTES=150)
    def test_competing_shared_saves_obey_scope_bytes(self):
        self.assertEqual(self.overlapping_saves("game", "game"), 413)

    @override_settings(STORE_GAME_BYTES=150)
    def test_competing_player_and_shared_saves_obey_total_game_bytes(self):
        self.assertEqual(self.overlapping_saves("player", "game"), 413)

    @patch.dict(views.MAX_KEYS, player=1)
    def test_competing_first_saves_for_one_guest_obey_key_limit(self):
        self.assertEqual(self.overlapping_saves("player", "player"), 409)
