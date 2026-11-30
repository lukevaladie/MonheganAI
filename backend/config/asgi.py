"""
ASGI entry point for both services.

On the platform service, /mcp goes to the MCP server, WebSockets go to the
relay, and everything else goes to Django. The games service is Django only.
Relay connections authenticate with short-lived tokens rather than the login
cookie, so there is no session or auth middleware around the WebSocket router.
"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

django_asgi_app = get_asgi_application()

from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402
from django.conf import settings  # noqa: E402

protocols = {"http": django_asgi_app}
mcp_app = None

if settings.PLATFORM_SERVICE:
    from mcp_server.asgi import McpApp
    from relay.routing import websocket_urlpatterns

    protocols["websocket"] = URLRouter(websocket_urlpatterns)
    mcp_app = McpApp()
else:
    from gamedata.matches import match_socket
    protocols["websocket"] = match_socket

router = ProtocolTypeRouter(protocols)


# Daphne buffers a request's whole body before the application sees it, so the
# cap is enforced twice: config.body_cap stops reading at the limit while the
# bytes arrive, and the wrapper below covers servers that stream the body.
MB = 1024 * 1024
KB = 1024
BODY_LIMITS = [("/api/html-upload", 3 * MB), ("/git/", 52 * MB), ("/api/asset-uploads/", 26 * MB), ("/mcp", 8 * MB),
               # Agent sign-in is anonymous and only ever sends a few short fields.
               ("/register", 16 * KB), ("/token", 16 * KB), ("/revoke", 16 * KB), ("/authorize", 16 * KB),
               # A game's saves are at most 64 KB of JSON; nothing else it posts is larger.
               ("/_platform/", 128 * KB)]
DEFAULT_BODY_LIMIT = 1 * MB


class BodyTooLarge(Exception):
    pass


def body_limit(path):
    return next((limit for prefix, limit in BODY_LIMITS if path.startswith(prefix)), DEFAULT_BODY_LIMIT)


from . import body_cap  # noqa: E402

body_cap.install(body_limit)


async def refuse_large_body(send):
    await send({"type": "http.response.start", "status": 413, "headers": [(b"content-type", b"text/plain")]})
    await send({"type": "http.response.body", "body": b"That request is too large.\n"})


async def healthz(send):
    await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/plain")]})
    await send({"type": "http.response.body", "body": b"ok"})


# Anonymous agent sign-in requests allowed per visitor address: (requests, seconds).
AGENT_SIGN_IN_LIMITS = {"/register": (20, 3600), "/authorize": (120, 3600)}


async def too_many(send):
    await send({"type": "http.response.start", "status": 429,
                "headers": [(b"content-type", b"application/json"), (b"retry-after", b"600")]})
    await send({"type": "http.response.body",
                "body": b'{"error":"temporarily_unavailable","error_description":"Too many requests. Try again later."}'})


async def route(scope, receive, send):
    path = scope["path"].rstrip("/") if scope["type"] == "http" else ""
    if mcp_app is not None and path in mcp_app.paths:
        limit = AGENT_SIGN_IN_LIMITS.get(path)
        if limit:
            from asgiref.sync import sync_to_async

            from . import ratelimit
            allowed = await sync_to_async(ratelimit.hit, thread_sensitive=False)(
                "agent" + path, ratelimit.scope_address(scope), *limit)
            if not allowed:
                await too_many(send)
                return
        scope = dict(scope, path=path, raw_path=path.encode())
        await mcp_app(scope, receive, send)
    else:
        await router(scope, receive, send)


async def application(scope, receive, send):
    if scope["type"] != "http":
        await route(scope, receive, send)
        return
    if scope["path"] == "/healthz":
        # Answered here so the host's health check works whatever Host header it sends.
        await healthz(send)
        return

    limit = body_limit(scope["path"])
    declared = dict(scope["headers"]).get(b"content-length", b"0")
    if declared.isdigit() and int(declared) > limit:
        await refuse_large_body(send)
        return

    received = 0
    started = False

    async def counting_receive():
        nonlocal received
        message = await receive()
        if message["type"] == "http.request":
            received += len(message.get("body", b""))
            if received > limit:
                raise BodyTooLarge
        return message

    async def tracking_send(message):
        nonlocal started
        started = started or message["type"] == "http.response.start"
        await send(message)

    try:
        await route(scope, counting_receive, tracking_send)
    except BodyTooLarge:
        if not started:
            await refuse_large_body(send)
