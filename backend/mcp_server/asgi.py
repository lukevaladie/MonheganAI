"""Mounts the MCP server inside the platform's ASGI app.

The MCP SDK expects its session manager to be started by an ASGI lifespan
event. Daphne does not send lifespan events, so the manager is started on the
first request instead and kept running for the life of the process.
"""

import asyncio


class McpApp:
    def __init__(self):
        from .server import build_app

        self._app = build_app()
        # /mcp itself, plus the OAuth endpoints and metadata documents the SDK serves.
        self.paths = {route.path for route in self._app.routes}
        self._ready = None
        self._runner = None

    async def _run(self, manager):
        async with manager.run():
            self._ready.set()
            await asyncio.Event().wait()

    async def _start(self):
        from .server import server

        if self._ready is None:
            self._ready = asyncio.Event()
            self._runner = asyncio.create_task(self._run(server.session_manager))
        await self._ready.wait()

    async def __call__(self, scope, receive, send):
        await self._start()
        await self._app(scope, receive, send)
