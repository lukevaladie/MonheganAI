"""Exercise HTML hosting, sharing and playtests on a disposable local deployment."""
import asyncio
import base64
import json
import os
import re
import secrets
import threading
from contextlib import asynccontextmanager, contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

import httpx2
from mcp import ClientSession
from mcp.client.auth import OAuthClientProvider
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.auth import AuthorizationCodeResult, OAuthClientMetadata
from playwright.async_api import async_playwright, expect

from verify_collaboration import PLATFORM, api, call, signup


GAME = """<!doctype html>
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Moonwalk</title><h1>First moon</h1>
<button onclick="document.querySelector('output').textContent='Jumped!'">Jump</button><output>Ready</output>
<button onclick="document.documentElement.requestFullscreen()">Fullscreen</button>"""
SECOND = GAME.replace("First moon", "Second moon")
# The standard harmless 68-byte EICAR antivirus test file. Keep it in memory.
EICAR = base64.b64decode(
    "WDVPIVAlQEFQWzRcUFpYNTQoUF4pN0NDKTd9JEVJQ0FSLVNUQU5EQVJELUFOVElWSVJVUy1URVNULUZJTEUhJEgrSCo="
)


@contextmanager
def creator_site(directory):
    class QuietHandler(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=directory)) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


@asynccontextmanager
async def connected_agent(context, callback_origin):
    """Approve the official MCP client's OAuth request in the creator's browser."""
    page = await context.new_page()
    callback_uri = callback_origin + "/callback.html"

    class SessionStorage:
        tokens = None
        client = None

        async def get_tokens(self):
            return self.tokens

        async def set_tokens(self, tokens):
            self.tokens = tokens

        async def get_client_info(self):
            return self.client

        async def set_client_info(self, client):
            self.client = client

    async def approve(url):
        await page.goto(url)
        await page.get_by_role("button", name="Allow", exact=True).click()

    async def callback():
        await page.wait_for_url(callback_uri + "?**")
        query = parse_qs(urlsplit(page.url).query)
        return AuthorizationCodeResult(**{key: value[0] for key, value in query.items()})

    storage = SessionStorage()
    provider = OAuthClientProvider(PLATFORM + "/mcp", OAuthClientMetadata(
        client_name="Hosting journey", redirect_uris=[callback_uri], token_endpoint_auth_method="none",
    ), storage, redirect_handler=approve, callback_handler=callback)
    try:
        async with httpx2.AsyncClient(auth=provider, trust_env=False) as http:
            async with streamable_http_client(PLATFORM + "/mcp", http_client=http) as streams:
                async with ClientSession(*streams) as session:
                    await session.initialize()
                    assert storage.tokens and storage.tokens.refresh_token
                    yield session
    finally:
        await page.close()


async def paste_embeds(page, directory, origin, latest, pinned):
    # Serve the exact clipboard markup from a real second HTTP origin.
    (directory / "index.html").write_text(
        '<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">'
        + '<main><section id="latest">' + latest + '</section><section id="pinned">' + pinned + "</section></main>",
        encoding="utf-8",
    )
    await page.goto(origin)
    for selector in ("#latest iframe", "#pinned iframe"):
        frame = page.locator(selector)
        await expect(frame).to_be_visible()
        assert urlsplit(await frame.get_attribute("src")).netloc != urlsplit(origin).netloc
        size = await frame.bounding_box()
        assert size and 0 < size["width"] <= page.viewport_size["width"]


async def play(scope, name):
    await expect(scope.get_by_role("heading", name=name)).to_be_visible()
    await scope.get_by_role("button", name="Jump").click()
    await expect(scope.locator("output")).to_have_text("Jumped!")
    await expect(scope.get_by_text("Leave feedback", exact=True)).to_have_count(0)
    await expect(scope.get_by_text(re.compile("report a safety|report this game", re.I))).to_have_count(0)


async def drop_file(page, selector, name, body):
    transfer = await page.evaluate_handle("""([name, body]) => {
        const transfer = new DataTransfer();
        transfer.items.add(new File([body], name, {type: 'text/html'}));
        return transfer;
    }""", [name, body])
    await page.locator(selector).dispatch_event("drop", {"dataTransfer": transfer})
    await transfer.dispose()


async def copy(page, label):
    await page.get_by_role("button", name=label, exact=True).click()
    await expect(page.get_by_role("status").filter(has_text=re.compile("copied", re.I))).to_be_visible()
    return await page.evaluate("navigator.clipboard.readText()")


async def latest_checkpoint(owner, slug):
    result = await call(owner, "list_checkpoints", project=slug, limit=1)
    return json.loads(result)[0]


async def check_upload(creator, title):
    await creator.goto(PLATFORM + "/upload")
    picker = creator.locator('input[type="file"]')
    await picker.set_input_files({
        "name": "missing.html", "mimeType": "text/html",
        "buffer": b'<!doctype html><title>Missing</title><script src="game-local.js"></script>',
    })
    await creator.get_by_role("button", name="Create playtest link").click()
    await expect(creator.get_by_text(re.compile("game-local.js"))).to_be_visible()
    await drop_file(creator, ".file-drop", "moonwalk.html", GAME)
    await creator.get_by_label("Game name").fill(title)
    await creator.get_by_label("Who can play?").select_option("link")
    await creator.get_by_role("button", name="Create playtest link").click()
    return await copy(creator, "Copy play link")


async def settings_feedback(creator, slug, enabled):
    await creator.goto(f"{PLATFORM}/games/{slug}?tab=settings")
    toggle = creator.get_by_role("checkbox", name=re.compile("feedback", re.I))
    await toggle.set_checked(enabled)
    await creator.get_by_role("button", name="Save", exact=True).click()
    await expect(creator.get_by_text("Saved.", exact=True)).to_be_visible()


async def private_picker(creator, guest, suffix):
    await creator.goto(PLATFORM + "/upload")
    await creator.locator('input[type="file"]').set_input_files({
        "name": "invite-only.html", "mimeType": "text/html", "buffer": GAME.encode(),
    })
    await creator.get_by_label("Game name").fill("Private moon " + suffix)
    await creator.get_by_label("Who can play?").select_option("private")
    await creator.get_by_role("button", name="Create playtest link").click()
    link = await copy(creator, "Copy play link")
    await expect(creator.get_by_role("button", name="Copy embed")).to_have_count(0)
    await guest.goto(link)
    await expect(guest.get_by_role("heading", name="Sign in")).to_be_visible()
    await creator.goto(link)
    await play(creator, "First moon")


async def journey(browser, directory, site):
    owner_context = await browser.new_context()
    guest_context = await browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="no-preference")
    await owner_context.grant_permissions(["clipboard-read", "clipboard-write"], origin=PLATFORM)
    await guest_context.grant_permissions(["clipboard-read", "clipboard-write"], origin=PLATFORM)
    creator, info, host = await owner_context.new_page(), await guest_context.new_page(), await guest_context.new_page()
    await info.goto(PLATFORM)
    hero = info.get_by_role("region", name=re.compile("Build any browser game"))
    features = info.get_by_role("region", name="Creator features")
    await expect(features.get_by_role("link")).to_have_count(6)
    await expect(features.get_by_role("heading", name="See what passed inspection")).to_be_visible()
    artwork = hero.get_by_role("img", name=re.compile("pixel-art puffins"))
    await expect(artwork).to_be_visible()
    await artwork.evaluate("img => img.decode()")
    toggle = hero.get_by_role("button", name="Pause homepage animations")
    await toggle.click()
    await expect(hero.get_by_role("button", name="Resume homepage animations")).to_be_visible()
    assert await artwork.locator("..").evaluate(
        "pier => getComputedStyle(pier, '::before').animationPlayState.split(', ').every(state => state === 'paused')"
    )
    await info.emulate_media(reduced_motion="reduce")
    await expect(hero.locator(".welcome__subject > span")).to_have_text("any game")
    await expect(hero.get_by_role("button")).to_have_count(0)
    await expect(hero.get_by_role("link", name="Connect your agent")).to_have_attribute("href", "/connect")
    await info.get_by_role("navigation", name="Main").get_by_role("link", name="Getting started", exact=True).click()
    await expect(info.get_by_role("heading", name="Make your first browser game")).to_be_visible()
    await expect(info.get_by_role("navigation", name="Guide sections").get_by_role("listitem")).to_have_count(4)
    await info.get_by_role("button", name="Play a round").click()
    await info.get_by_role("button", name="Pause", exact=True).click()
    await expect(info.get_by_role("button", name="Resume", exact=True)).to_be_visible()
    await info.get_by_role("link", name="Connect an agent", exact=True).click()
    await expect(info.get_by_role("heading", name="Connect an agent")).to_be_visible()
    suffix = secrets.token_hex(4)
    title = "Moonwalk " + suffix
    await creator.goto(PLATFORM + "/signup")
    await signup(creator, "maker" + suffix, secrets.token_urlsafe(18))
    await creator.get_by_role("link", name=re.compile("connect.*agent", re.I)).first.click()
    await expect(creator).to_have_url(re.compile("/connect"))
    link = await check_upload(creator, title)
    await info.goto(link)
    await play(info, "First moon")

    (directory / "callback.html").write_text("<title>Agent connected</title>", encoding="utf-8")
    async with connected_agent(owner_context, site) as owner:
        tools = await owner.list_tools()
        assert "get_revision_status" in {tool.name for tool in tools.tools}
        projects = await api(creator, "projects", method="GET")
        slug = next(p["slug"] for p in projects if p["name"] == title)
        checkpoint = await latest_checkpoint(owner, slug)
        assert link.rstrip("/") == checkpoint["url"].rstrip("/") and not checkpoint["published"]
        assert not any(g["slug"] == slug for g in await api(creator, "arcade", method="GET"))
        first_id = checkpoint["id"]
        revision_page = f"{PLATFORM}/arcade/{slug}?revision={first_id}"
        await info.goto(revision_page)
        await expect(info.get_by_role("heading", name=title)).to_be_visible()
        feedback_button = info.get_by_text("Leave feedback", exact=True)
        report_button = info.get_by_text(re.compile("report a safety|report this game", re.I))
        await expect(feedback_button).to_have_count(0)
        await expect(report_button).to_be_visible()
        report = "QA safety report for revision one."
        await report_button.click()
        await info.get_by_label("What should platform moderators review?").fill(report)
        await info.get_by_role("button", name="Send safety report").click()
        await expect(info.get_by_text("Your report was sent to platform moderators.")).to_be_visible()
        await settings_feedback(creator, slug, True)
        await info.reload()
        await feedback_button.click()
        note = "The jump felt late on revision one. <em>player text</em>"
        await info.locator("textarea:visible").fill(note)
        await info.get_by_role("button", name="Send feedback").click()
        await expect(info.get_by_text("Your feedback was sent to the creator.")).to_be_visible()
        await creator.goto(f"{PLATFORM}/games/{slug}?tab=feedback")
        await expect(creator.get_by_text(note, exact=True)).to_be_visible()
        assert await creator.locator("em").filter(has_text="player text").count() == 0
        feedback = await call(owner, "list_playtest_feedback", project=slug)
        assert note in feedback and first_id in feedback and report not in feedback
        await settings_feedback(creator, slug, False)
        await info.reload()
        await expect(feedback_button).to_have_count(0)
        await expect(report_button).to_be_visible()

        await call(owner, "publish_version", project=slug, checkpoint=first_id)
        release_page = f"{PLATFORM}/arcade/{slug}"
        await info.goto(release_page)
        release = await copy(info, "Copy play link")
        latest = await copy(info, "Copy embed")
        await info.get_by_label("Version to share").select_option("revision")
        pinned = await copy(info, "Copy embed")
        assert latest != pinned
        await paste_embeds(host, directory, site, latest, pinned)
        for selector in ("#latest iframe", "#pinned iframe"):
            await play(host.frame_locator(selector), "First moon")
        embedded = host.frame_locator("#pinned iframe")
        await embedded.get_by_role("button", name="Fullscreen").click()
        await expect(embedded.locator(":fullscreen")).to_have_count(1)
        await expect(embedded.get_by_text("Leave feedback", exact=True)).to_have_count(0)
        await host.evaluate("document.exitFullscreen()")
        await call(owner, "write_file", project=slug, path="index.html", content=SECOND)
        await call(owner, "save_checkpoint", project=slug, message="New moon")
        second = await latest_checkpoint(owner, slug)
        await call(owner, "publish_version", project=slug, checkpoint=second["id"])
        await host.reload()
        await play(host.frame_locator("#latest iframe"), "Second moon")
        await play(host.frame_locator("#pinned iframe"), "First moon")
        await info.goto(release)
        await play(info, "Second moon")

        await call(owner, "update_game_page", project=slug, allow_forks=True)
        remixer = await browser.new_page()
        await remixer.goto(PLATFORM + "/signup")
        await signup(remixer, "remixer" + suffix, secrets.token_urlsafe(18))
        await remixer.goto(release_page)
        await remixer.get_by_role("button", name="Remix", exact=True).click()
        await expect(remixer.get_by_role("heading", name=title + " remix")).to_be_visible()
        credit = remixer.get_by_role("tabpanel", name="Code").get_by_text(re.compile("Remixed from " + title))
        await expect(credit).to_contain_text(second["id"])
        await remixer.get_by_role("tab", name="History").click()
        fork_play = await remixer.get_by_role("link", name="Play", exact=True).get_attribute("href")
        await remixer.goto(fork_play)
        await play(remixer, "Second moon")
        await remixer.close()

        # Git stores the harmless antivirus fixture in PostgreSQL. A file on a
        # developer's workstation might be removed by the host's own antivirus.
        await call(owner, "write_file", project=slug, path="scanner-test.txt", content=EICAR.decode("ascii"))
        await call(owner, "save_checkpoint", project=slug, message="Antivirus test")
        eicar_build = await latest_checkpoint(owner, slug)
        result = await info.goto(eicar_build["url"])
        assert result.status == 403
        await expect(info.locator("body")).to_contain_text(re.compile("Eicar", re.I))
        await call(owner, "delete_file", project=slug, path="scanner-test.txt")
        # A separate uploaded asset is checked even if its URL is never referenced.
        await creator.goto(f"{PLATFORM}/games/{slug}?tab=assets")
        await creator.get_by_label("Upload a file").set_input_files({
            "name": "unfinished.wasm", "mimeType": "application/wasm", "buffer": b"\x00asm",
        })
        await expect(creator.get_by_text("unfinished.wasm", exact=True)).to_be_visible()
        await call(owner, "write_file", project=slug, path="index.html", content=GAME.replace("First moon", "Blocked moon"))
        await call(owner, "save_checkpoint", project=slug, message="Scanner fixture")
        blocked = await latest_checkpoint(owner, slug)
        result = await info.goto(blocked["url"])
        assert result.status >= 400
        await expect(info.locator("body")).to_contain_text("WebAssembly validation failed")
        await expect(info.get_by_role("heading", name="Blocked moon")).to_have_count(0)
        attempted = await owner.call_tool("publish_version", {"project": slug, "checkpoint": blocked["id"]})
        assert attempted.is_error
        await info.goto(release)
        await play(info, "Second moon")

        await call(owner, "update_game_page", project=slug, private=True)
        await info.goto(link)
        await expect(info.get_by_role("heading", name="Sign in")).to_be_visible()
        await host.reload()
        for selector in ("#latest iframe", "#pinned iframe"):
            await expect(host.frame_locator(selector).get_by_role("button", name="Jump")).to_have_count(0)
        await creator.goto(link)
        await play(creator, "First moon")

    await private_picker(creator, info, suffix)
    await guest_context.close()
    await owner_context.close()
    print("Passed HTML upload, missing files, revision links, opt-in feedback, creator reads, mobile cross-origin "
          "released and pinned embeds, private access, blocked EICAR and invalid WASM, and prior release availability.")


async def main():
    with TemporaryDirectory() as directory, creator_site(directory) as site:
        async with async_playwright() as driver:
            browser = await driver.chromium.launch(channel=os.environ.get("JOURNEY_BROWSER") or None)
            try:
                await journey(browser, Path(directory), site)
            finally:
                await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
