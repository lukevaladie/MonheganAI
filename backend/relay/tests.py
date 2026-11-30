import asyncio
from unittest import mock

from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.test import TransactionTestCase, override_settings

from gamedata.tokens import room_ticket

from . import consumers
from .routing import websocket_urlpatterns


class Someone:
    def __init__(self, public_id, name, user_id=None):
        self.public_id, self.name, self.user_id = public_id, name, user_id


@override_settings(
    GAMES_BASE_DOMAIN="games.test", CHANNEL_LAYERS={"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
)
class RelayTests(TransactionTestCase):
    def setUp(self):
        from accounts.models import User
        from projects.models import Project
        self.game = Project.objects.create(slug="racer", name="Racer", created_by=User.objects.create_user("owner"))
        consumers._room_sizes.clear()

    async def join(self, player, room="lobby", label="racer", origin=None, ticket=None):
        """Connect and return (socket, the participant the room says we are), or (None, close code)."""
        player.project_id = self.game.pk
        ticket = ticket or room_ticket(player, label, room)
        origin = origin or f"http://{label}.games.test:8001"
        socket = WebsocketCommunicator(
            URLRouter(websocket_urlpatterns), f"/relay?ticket={ticket}", headers=[(b"origin", origin.encode())]
        )
        connected, code = await socket.connect()
        if not connected:
            return None, code
        first = await socket.receive_json_from()
        return socket, first.get("you") or first

    async def drain(self, *sockets):
        for socket in sockets:
            while not await socket.receive_nothing(timeout=0.05):
                await socket.receive_json_from()

    @override_settings(GAMES_BASE_DOMAIN="", SINGLE_GAME_HOST="games-service.onrender.com", SINGLE_GAME_SLUG="racer")
    async def test_single_render_origin_hosts_only_the_published_room(self):
        origin = "https://games-service.onrender.com"
        first, identity = await self.join(Someone("ada1", "Ada"), origin=origin)
        second, _ = await self.join(Someone("ben1", "Ben"), origin=origin)
        await self.drain(first, second)
        await first.send_json_to({"type": "send", "data": {"x": 1}})
        self.assertEqual((await second.receive_json_from())["from"], identity["id"])
        rejected, _ = await self.join(Someone("third", "Third"), origin=origin, label="racer--cp-deadbeef")
        self.assertIsNone(rejected)
        await first.disconnect()
        await second.disconnect()

    async def test_players_learn_of_each_other_and_exchange_messages(self):
        ada, ada_is = await self.join(Someone("ada1", "Ada", user_id=7))
        ben, ben_is = await self.join(Someone("ben1", "Ben"))
        self.assertEqual((ada_is["playerId"], ada_is["name"], ada_is["guest"]), ("ada1", "Ada", False))
        self.assertTrue(ben_is["guest"])
        self.assertEqual(await ada.receive_json_from(), {"type": "join", "player": ben_is})
        self.assertEqual(await ben.receive_json_from(), {"type": "join", "player": ada_is})

        await ada.send_json_to({"type": "send", "data": {"x": 3}})
        self.assertEqual(await ben.receive_json_from(), {"type": "message", "from": ada_is["id"], "data": {"x": 3}})
        self.assertTrue(await ada.receive_nothing())  # no echo to the sender

        await ben.disconnect()
        self.assertEqual(await ada.receive_json_from(), {"type": "leave", "player": ben_is})
        await ada.disconnect()

    async def test_two_tabs_of_one_person_are_two_participants(self):
        ada = Someone("ada1", "Ada", user_id=7)
        first, first_is = await self.join(ada)
        second, second_is = await self.join(ada)
        self.assertEqual(first_is["playerId"], second_is["playerId"])
        self.assertNotEqual(first_is["id"], second_is["id"])
        self.assertEqual((await first.receive_json_from())["player"], second_is)
        await second.send_json_to({"type": "send", "data": "hi"})
        self.assertEqual((await first.receive_json_from())["from"], second_is["id"])

        third, _ = await self.join(Someone("cy01", "Cy"))
        await self.drain(first, second, third)
        await second.disconnect()
        self.assertEqual((await third.receive_json_from())["player"], second_is)  # only that tab left
        self.assertTrue(await third.receive_nothing())
        await first.disconnect()
        await third.disconnect()

    async def test_a_message_can_be_sent_to_one_participant(self):
        ada, _ = await self.join(Someone("ada1", "Ada"))
        ben, _ = await self.join(Someone("ben1", "Ben"))
        cy, cy_is = await self.join(Someone("cy01", "Cy"))
        await self.drain(ada, ben, cy)
        await ada.send_json_to({"type": "send", "data": "psst", "to": cy_is["id"]})
        self.assertEqual((await cy.receive_json_from())["data"], "psst")
        self.assertTrue(await ben.receive_nothing())
        for socket in (ada, ben, cy):
            await socket.disconnect()

    @override_settings(PUBLISHER_ROOMS=3)
    async def test_simultaneous_room_admission_stays_within_cap(self):
        requests = [self.join(Someone(str(i), "Player"), room=f"room-{i}") for i in range(16)]
        joined = await asyncio.gather(*requests)
        sockets = [socket for socket, _ in joined if socket]
        try:
            self.assertEqual(len(sockets), 3)
        finally:
            await asyncio.gather(*(socket.disconnect() for socket in sockets))

    @override_settings(PUBLISHER_ROOMS=2)
    async def test_release_groups_and_publisher_quota(self):
        def ticket(revision, room):
            player = Someone("ada1", "Ada")
            player.project_id = self.game.pk
            return room_ticket(player, "racer", room, revision=revision, owner=self.game.created_by_id)
        first, _ = await self.join(Someone("first", "First"), ticket=ticket("a"*40, "one"))
        second, _ = await self.join(Someone("second", "Second"), ticket=ticket("b"*40, "one"))
        await first.send_json_to({"type": "send", "data": 1})
        self.assertTrue(await second.receive_nothing())
        self.assertIsNone((await self.join(Someone("third", "Third"), ticket=ticket("b"*40, "two")))[0])
        await first.disconnect()
        third, _ = await self.join(Someone("third", "Third"), ticket=ticket("b"*40, "two"))
        self.assertIsNotNone(third)
        await second.disconnect()
        await third.disconnect()

    async def test_changed_plan_controls_new_rooms_and_keeps_existing_room_open(self):
        from accounts.models import HostingPlan, User
        plan = await HostingPlan.objects.acreate(name="Test", relay_rooms=1, server_matches=3)
        await User.objects.filter(pk=self.game.created_by_id).aupdate(hosting_plan=plan)
        first, _ = await self.join(Someone("one", "One"))
        try:
            await HostingPlan.objects.filter(pk=plan.pk).aupdate(relay_rooms=0)
            other, code = await self.join(Someone("two", "Two"), room="other")
            self.assertEqual((other, code), (None, consumers.FULL))
            guest, _ = await self.join(Someone("three", "Three"))
            self.assertIsNotNone(guest)
            await guest.disconnect()
        finally:
            await first.disconnect()

    @override_settings(PUBLISHER_ROOMS=3)
    async def test_rooms_and_versions_are_separate(self):
        ada, _ = await self.join(Someone("ada1", "Ada"), room="one")
        ben, _ = await self.join(Someone("ben1", "Ben"), room="two")
        cy, _ = await self.join(Someone("cy01", "Cy"), room="one", label="racer--cp-abcdef123456")
        await ada.send_json_to({"type": "send", "data": 1})
        self.assertTrue(await ben.receive_nothing())
        self.assertTrue(await cy.receive_nothing())
        for socket in (ada, ben, cy):
            await socket.disconnect()

    async def test_a_ticket_is_required_and_only_works_from_its_own_game(self):
        self.assertIsNone((await self.join(Someone("x", "x"), ticket="forged"))[0])
        self.assertIsNone((await self.join(Someone("x", "x"), origin="http://other.games.test"))[0])
        self.assertIsNone((await self.join(Someone("x", "x"), origin="https://evil.example"))[0])

    async def test_frames_that_make_no_sense_are_ignored(self):
        ada, _ = await self.join(Someone("ada1", "Ada"))
        ben, _ = await self.join(Someone("ben1", "Ben"))
        await self.drain(ada, ben)
        await ada.send_to(text_data="not json")
        await ada.send_to(text_data="[1, 2]")
        await ada.send_to(bytes_data=b"\x00\x01")
        await ada.send_json_to({"type": "launch"})
        await ada.send_json_to({"type": "send", "data": "still here", "to": {"not": "an id"}})
        self.assertEqual((await ben.receive_json_from())["data"], "still here")
        await ada.disconnect()
        await ben.disconnect()

    async def test_oversized_and_too_frequent_messages_are_dropped_with_a_warning(self):
        ada, _ = await self.join(Someone("ada1", "Ada"))
        ben, _ = await self.join(Someone("ben1", "Ben"))
        await self.drain(ada, ben)
        await ada.send_json_to({"type": "send", "data": "x" * 20000})
        self.assertEqual((await ada.receive_json_from())["error"], "That message is too large.")
        self.assertTrue(await ben.receive_nothing())

        with mock.patch.object(consumers, "_clock", return_value=1000.0):  # all within one second
            for n in range(consumers.MAX_MESSAGES_PER_SECOND + 5):
                await ada.send_json_to({"type": "send", "data": n})
            self.assertIn("too fast", (await ada.receive_json_from())["error"])
            self.assertTrue(await ada.receive_nothing())  # warned once, not once per message
        received = 0
        while not await ben.receive_nothing(timeout=0.05):
            await ben.receive_json_from()
            received += 1
        self.assertEqual(received, consumers.MAX_MESSAGES_PER_SECOND)
        await ada.disconnect()
        await ben.disconnect()

    async def test_saying_here_reaches_the_others_but_not_too_often(self):
        ada, ada_is = await self.join(Someone("ada1", "Ada"))
        ben, _ = await self.join(Someone("ben1", "Ben"))
        await self.drain(ada, ben)
        await ada.send_json_to({"type": "here"})
        await ada.send_json_to({"type": "here"})
        self.assertEqual(await ben.receive_json_from(), {"type": "here", "player": ada_is})
        self.assertTrue(await ben.receive_nothing())
        await ada.disconnect()
        await ben.disconnect()

    async def test_making_game_private_invalidates_pending_guest_ticket(self):
        guest = Someone("guest", "Guest")
        guest.project_id = self.game.pk
        ticket = room_ticket(guest, "racer", "lobby")
        self.game.private = True
        await self.game.asave(update_fields=["private"])
        self.assertIsNone((await self.join(guest, ticket=ticket))[0])

    async def test_a_full_room_turns_people_away_and_frees_a_place_when_someone_leaves(self):
        with mock.patch.object(consumers, "MAX_ROOM_SIZE", 2):
            ada, _ = await self.join(Someone("ada1", "Ada"))
            ben, _ = await self.join(Someone("ben1", "Ben"))
            turned_away, said = await self.join(Someone("cy01", "Cy"))
            self.assertEqual(said, {"type": "error", "error": "This room is full."})
            await turned_away.disconnect()
            await ben.disconnect()
            cy, cy_is = await self.join(Someone("cy01", "Cy"))
            self.assertEqual(cy_is["name"], "Cy")
            await ada.disconnect()
            await cy.disconnect()
        self.assertEqual(sum(consumers._room_sizes.values()), 0)

    async def test_other_socket_addresses_are_closed(self):
        socket = WebsocketCommunicator(URLRouter(websocket_urlpatterns), "/elsewhere")
        connected, _ = await socket.connect()
        self.assertFalse(connected)
