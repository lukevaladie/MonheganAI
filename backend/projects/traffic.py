"""Origin payload bytes served for games. These estimates never gate play."""
import logging
import time

from channels.db import database_sync_to_async
from django.db import DatabaseError, connection
from django.utils import timezone


def record_bytes(owner_id, size):
    if not owner_id or not size:
        return
    try:
        # One atomic write even on the first request of the day. Authoring updates
        # only its own columns on this same daily row.
        with connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO projects_publisherusage (owner_id, day, uploads, scans, traffic_bytes)
                   VALUES (%s, %s, 0, 0, %s)
                   ON CONFLICT (owner_id, day) DO UPDATE
                   SET traffic_bytes = projects_publisherusage.traffic_bytes + EXCLUDED.traffic_bytes""",
                [owner_id, timezone.localdate(), size],
            )
    except DatabaseError:
        logging.getLogger(__name__).exception("Could not record game traffic")


class SocketTraffic:
    """Write at most once per minute during play, then flush the balance on close."""
    def __init__(self, owner_id):
        self.owner_id = owner_id
        self.pending = 0
        self.last_flush = time.monotonic()

    async def sent(self, size):
        self.pending += size
        if time.monotonic() - self.last_flush >= 60:
            await self.flush()

    async def flush(self):
        size, self.pending = self.pending, 0
        self.last_flush = time.monotonic()
        if size:
            await database_sync_to_async(record_bytes)(self.owner_id, size)
