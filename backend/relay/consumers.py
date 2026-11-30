"""Relay rooms: the platform passes messages between the players in a room.

All game logic stays in the browsers. A connection is admitted by a ticket
the games service signed a moment earlier, which names the player, the room
and the version of the game, so nothing here reads a login cookie.

Everyone in a room is a participant with an id of their own, even two tabs of
the same person, so a room can tell them apart and one of them leaving does
not remove the other.

Nobody keeps a list of who is in a room. A newcomer announces itself and
everyone already there answers; after that each participant says "here" now
and then, so the others can tell when one has gone without saying goodbye.
"""

import asyncio
import hashlib
import json
import secrets
import time
from collections import Counter
from urllib.parse import parse_qs, urlsplit

from channels.generic.websocket import AsyncWebsocketConsumer
from django.db.models import Q
from django.utils import timezone

from accounts.models import HostingLimits
from gamedata.tokens import read_room_ticket
from projects.models import Project, PlaySession
from projects.traffic import SocketTraffic
from serving.addresses import parse_host

MAX_MESSAGE_BYTES = 16 * 1024
# A game sending positions every frame stays well under this.
MAX_MESSAGES_PER_SECOND = 90
# Counted in each server process, which is exact while there is one of them.
MAX_ROOM_SIZE = 32
SECONDS_BETWEEN_HERE = 5

REFUSED = 4401
FULL = 4409

_room_sizes = Counter()
_publisher_rooms = Counter()


def _clock():
    """Seconds on a clock that only goes forward. A function of our own, so tests can stop it."""
    return time.monotonic()


class RoomConsumer(AsyncWebsocketConsumer):
    group = None
    _second = 0
    _sent = 0
    _last_here = 0.0

    def _from_the_game(self, label):
        """Only a page on that game's own address may use its ticket."""
        origin = dict(self.scope["headers"]).get(b"origin", b"").decode()
        target = parse_host(urlsplit(origin).hostname or "")
        return bool(target and target.label == label)

    async def _say(self, **message):
        data = json.dumps(message)
        await self.send(text_data=data)
        if self.group:
            await self.traffic.sent(len(data))  # json.dumps emits ASCII by default.

    async def permitted(self, ticket):
        project_id = ticket["project"]
        if ticket.get("grant"):
            admitted = await PlaySession.objects.filter(
                pk=ticket["grant"], membership__project_id=project_id, membership__project__suspended=False, membership__user__is_active=True,
                session__expire_date__gt=timezone.now(),
            ).aexists()
        else:
            admitted = await Project.objects.filter(pk=project_id, private=False, suspended=False).aexists()
        if not admitted:
            return False
        from serving.models import BuildReview
        recalled = BuildReview.objects.filter(Q(disabled=True) | Q(status="flagged"),
            project_id=project_id, revision=ticket.get("revision", ""))
        return not await recalled.aexists()

    async def watch_admission(self, ticket):
        while True:
            await asyncio.sleep(10)
            if not await self.permitted(ticket):
                await self.close(code=REFUSED)
                return

    async def connect(self):
        query = parse_qs(self.scope["query_string"].decode())
        ticket = read_room_ticket(query.get("ticket", [""])[0])
        if ticket is None or not self._from_the_game(ticket["label"]):
            await self.close(code=REFUSED)
            return
        project_id = ticket.get("project")
        if not await self.permitted(ticket):
            await self.close(code=REFUSED)
            return
        room = f"{project_id}/{ticket['label']}/{ticket.get('revision', 'legacy')}/{ticket['room']}".encode()
        group = "room." + hashlib.sha256(room).hexdigest()[:40]
        project = await Project.objects.select_related("created_by__hosting_plan").filter(pk=project_id).afirst()
        if project is None:
            await self.close(code=REFUSED)
            return
        capacity = HostingLimits.for_creator(project.created_by).relay_rooms
        if _room_sizes[group] >= MAX_ROOM_SIZE:
            await self.accept()
            await self._say(type="error", error="This room is full.")
            await self.close(code=FULL)
            return

        self.publisher = project.created_by_id
        self.traffic = SocketTraffic(self.publisher)
        if not _room_sizes[group]:
            if _publisher_rooms[self.publisher] >= capacity:
                await self.close(code=FULL)
                return
            _publisher_rooms[self.publisher] += 1
        self.group = group
        _room_sizes[group] += 1
        self.me = {
            "id": secrets.token_hex(5),
            "playerId": ticket["id"],
            "name": ticket["name"],
            "guest": bool(ticket.get("guest", True)),
        }
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()
        await self._say(type="welcome", you=self.me)
        await self._tell_room("room.join")
        self.watcher = asyncio.create_task(self.watch_admission(ticket))

    async def disconnect(self, code):
        watcher = getattr(self, "watcher", None)
        if watcher is not None:
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)
        if self.group:
            _room_sizes[self.group] -= 1
            if _room_sizes[self.group] <= 0:
                del _room_sizes[self.group]
                _publisher_rooms[self.publisher] -= 1
                if not _publisher_rooms[self.publisher]:
                    del _publisher_rooms[self.publisher]
            await self.channel_layer.group_discard(self.group, self.channel_name)
            await self._tell_room("room.leave")
            await self.traffic.flush()

    async def _tell_room(self, kind, **extra):
        event = {"type": kind, "player": self.me, "channel": self.channel_name, **extra}
        await self.channel_layer.group_send(self.group, event)

    async def receive(self, text_data=None, bytes_data=None):
        """Anything that is not a message we understand is ignored, never an error."""
        if self.group is None or text_data is None:
            return
        if len(text_data) > MAX_MESSAGE_BYTES + 256:
            await self._say(type="error", error="That message is too large.")
            return
        try:
            content = json.loads(text_data)
        except ValueError:
            return
        if not isinstance(content, dict):
            return

        if content.get("type") == "here":
            now = _clock()
            if now - self._last_here >= SECONDS_BETWEEN_HERE:
                self._last_here = now
                await self._tell_room("room.here")
        elif content.get("type") == "send":
            await self._relay(content)

    async def _relay(self, content):
        second = int(_clock())
        if second != self._second:
            self._second, self._sent = second, 0
        self._sent += 1
        if self._sent > MAX_MESSAGES_PER_SECOND:
            if self._sent == MAX_MESSAGES_PER_SECOND + 1:
                await self._say(type="error", error="Sending too fast; messages are being dropped.")
            return
        data = content.get("data")
        if len(json.dumps(data)) > MAX_MESSAGE_BYTES:
            await self._say(type="error", error="That message is too large.")
            return
        to = content.get("to")
        await self._tell_room("room.message", data=data, to=to if isinstance(to, str) else None)

    # --- events from the room ---

    async def room_join(self, event):
        if event["channel"] == self.channel_name:
            return
        await self._say(type="join", player=event["player"])
        await self.channel_layer.send(event["channel"], {"type": "room.present", "player": self.me})

    async def room_present(self, event):
        await self._say(type="join", player=event["player"])

    async def room_here(self, event):
        if event["channel"] != self.channel_name:
            await self._say(type="here", player=event["player"])

    async def room_leave(self, event):
        await self._say(type="leave", player=event["player"])

    async def room_message(self, event):
        if event["channel"] == self.channel_name:
            return
        if event.get("to") and event["to"] != self.me["id"]:
            return
        await self._say(type="message", **{"from": event["player"]["id"]}, data=event["data"])


class NoSuchSocket(AsyncWebsocketConsumer):
    """Any other WebSocket address: close it, rather than raise."""

    async def connect(self):
        await self.close()
