"""Gate Colyseus seats on the same checked revision and play grant as the browser game."""
import asyncio
import atexit
import json
import os
import re
import secrets
import subprocess
import tempfile
import threading
import time
from http.cookies import SimpleCookie
from pathlib import Path
from urllib import error, request as http
from urllib.parse import parse_qs, urlencode

from channels.db import database_sync_to_async
from django.core import signing
from django.http import FileResponse, JsonResponse
from django.utils import timezone
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from accounts.models import HostingLimits
from projects.models import PlaySession
from serving.access import ACCESS, _cookie, _read
from serving.addresses import _origin, parse_host
from serving.models import BuildReview
from serving.review import match_policy
from serving.views import _blob
from .views import _body, _error, as_player

from serving.versions import RELEASES, release

SALT = "authoritative-seat-v1"
hosts = {}
lock = threading.Lock()


@atexit.register
def stop():
    for process, _, _ in hosts.values():
        if process.poll() is None:
            process.terminate()


def start(version):
    """Use the checkpoint's registered Node runtime for seats and connections."""
    with lock:
        existing = hosts.get(version)
        if existing and existing[0].poll() is None:
            return existing
        directory = RELEASES[version].directory
        control_token = secrets.token_urlsafe(32)
        with tempfile.TemporaryDirectory() as temp:
            ready = Path(temp) / "ports.json"
            env = {k: v for k, v in os.environ.items() if k.upper() in {
                "PATH", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR", "LD_LIBRARY_PATH", "HOME", "NODE_EXTRA_CA_CERTS"
            }}
            env.update(MATCH_CONTROL=control_token, MATCH_READY=str(ready))
            process = subprocess.Popen(["node", "--max-old-space-size=96", str(directory / "managed.mjs")],
                                       cwd=directory, env=env, stdin=subprocess.PIPE)
            try:
                for _ in range(160):
                    if ready.exists():
                        instance = process, json.loads(ready.read_text()), control_token
                        hosts[version] = instance
                        return instance
                    if process.poll() is not None:
                        break
                    time.sleep(.05)
            except BaseException:
                process.terminate()
                raise
            process.terminate()
            raise OSError("Match host did not start.")


def browser_client(request):
    client_js = release(request.game_review).client
    if not client_js.is_file():
        return _error(503, "The match browser client is unavailable on this host.")
    return FileResponse(client_js.open("rb"), content_type="text/javascript")


@as_player
def reserve(request, player):
    if request.method != "POST":
        return _error(405, "Use POST.")
    project, _, label = request.game
    body = _body(request)
    room = body.get("room")
    if not isinstance(room, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,60}", room):
        return _error(400, "Choose a room name of up to 60 letters, digits, hyphens or underscores.")
    store, tree, *_ = request.game_build
    rules = _blob(store, tree, "server/rules.json")
    if not rules or rules.raw_length() > 32768:
        return _error(422, "Include server/rules.json in this checkpoint and keep it within 32 KiB.")
    review = request.game_review
    if body.get("revision") != review.revision:
        return _error(409, "This version changed. Reload the game to join a match with the matching rules.")
    try:
        parsed = json.loads(rules.data)
        payload = json.dumps({"scope": f"{project.pk}/{label}/{review.pk}", "room": room,
                              "subject": str(player.public_id), "rules": parsed, "publisher": project.created_by_id,
                              "roomLimit": HostingLimits.for_creator(project.created_by).server_matches}, allow_nan=False).encode()
    except (ValueError, RecursionError, UnicodeError):
        return _error(422, "Use valid JSON with finite numbers in server/rules.json.")
    try:
        _, ports, control_token = start(review.runtime_version)
        req = http.Request(f"http://127.0.0.1:{ports['control']}/reserve", data=payload,
                           headers={"Authorization": control_token, "Content-Type": "application/json"})
        with http.build_opener(http.ProxyHandler({})).open(req, timeout=4) as response:
            seat = json.load(response)
    except error.HTTPError as exc:
        return _error(409, json.loads(exc.read()).get("error", "The match is full."))
    except (OSError, ValueError):
        return _error(503, "The match host is restarting. Try the room link again shortly.")
    seat.pop("publicAddress", None)
    ticket = signing.dumps({
        "label": label, "review": review.pk, "project": project.pk, "grant": getattr(request, "play_grant_id", None),
        "runtime": review.runtime_version, "owner": project.created_by_id,
        "process": seat["processId"], "room": seat["roomId"], "session": seat["sessionId"],
    }, salt=SALT, compress=True)
    return JsonResponse({"seat": seat, "endpoint": _origin(label) + "_platform/match/" + ticket},
                        headers={"Cache-Control": "no-store"})


@database_sync_to_async
def admitted(ticket, cookie):
    build = BuildReview.objects.filter(pk=ticket["review"], project_id=ticket["project"],
                                       disabled=False, project__suspended=False).values("runtime_version", "rules",
        "project__private", "project__published_sha", "status", "revision", "file_count").first()
    if (not build or build["runtime_version"] != ticket.get("runtime", "1") or
            build["rules"] != match_policy(build["runtime_version"]) or
            ("--" not in ticket["label"] and not build["project__published_sha"])):
        return False
    if build["status"] != "approved" and not (
        "--" not in ticket["label"] and build["project__published_sha"] == build["revision"]
        and build["status"] in {"pending", "failed"} and build["file_count"]
    ):
        return False
    if not build["project__private"]:
        return True
    grant = _read(cookie, ACCESS, 3600)
    return bool(ticket["grant"] and grant.get("label") == ticket["label"] and grant.get("grant") == ticket["grant"]
                and PlaySession.objects.filter(pk=ticket["grant"], membership__project_id=ticket["project"],
                                               membership__user__is_active=True,
                                               session__expire_date__gt=timezone.now()).exists())


async def match_socket(scope, receive, send):
    if (await receive())["type"] != "websocket.connect":
        return
    headers = dict(scope["headers"])
    target = parse_host(headers.get(b"host", b"").decode("latin1"))
    path = re.fullmatch(r"/_platform/match/([^/]{1,1000})/([\w-]{1,64})/([\w-]{1,64})", scope["path"])
    origin = headers.get(b"origin", b"").decode("latin1")
    cookie = SimpleCookie()
    cookie.load(headers.get(b"cookie", b"").decode("latin1"))
    play = cookie.get(_cookie("play"))
    play = play.value if play else ""
    try:
        ticket = signing.loads(path[1], salt=SALT, max_age=60) if path else {}
    except signing.BadSignature:
        ticket = {}
    session = parse_qs(scope["query_string"].decode("ascii", "replace")).get("sessionId", [])
    host = hosts.get(ticket.get("runtime", "1"))
    if not (path and target and origin == _origin(target.label).rstrip("/") and ticket.get("label") == target.label
            and [ticket.get("process"), ticket.get("room")] == [path[2], path[3]]
            and session == [ticket.get("session")] and host and host[0].poll() is None and await admitted(ticket, play)):
        await send({"type": "websocket.close", "code": 4403})
        return
    query = urlencode({"sessionId": session[0]})
    from projects.traffic import SocketTraffic
    from projects.models import Project
    owner = ticket.get("owner") or await Project.objects.filter(pk=ticket["project"]).values_list("created_by_id", flat=True).afirst()
    traffic = SocketTraffic(owner)
    uri = f"ws://127.0.0.1:{host[1]['transport']}/{path[2]}/{path[3]}?{query}"
    try:
        async with connect(uri, proxy=None, open_timeout=4, max_size=65536, compression=None) as upstream:
            await send({"type": "websocket.accept"})

            async def from_game():
                while True:
                    event = await receive()
                    data = event.get("bytes")
                    if event["type"] == "websocket.disconnect" or data is None or len(data) > 4096:
                        return
                    await upstream.send(data)

            async def from_match():
                async for frame in upstream:
                    await send({"type": "websocket.send", "bytes": frame})
                    await traffic.sent(len(frame))

            async def recheck():
                while True:
                    await asyncio.sleep(10)
                    if not await admitted(ticket, play):
                        return

            tasks = [asyncio.create_task(fn()) for fn in (from_game, from_match, recheck)]
            try:
                await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
    except (OSError, WebSocketException, TimeoutError):
        pass
    finally:
        await traffic.flush()
    await send({"type": "websocket.close", "code": 1001})
