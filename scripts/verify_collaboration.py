"""Browser journey for a disposable local deployment. See docs/local-development.md."""
import asyncio
import base64
import json
import os
import secrets
import shutil
import subprocess
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4
from io import BytesIO
from zipfile import ZipFile

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from playwright.async_api import async_playwright, expect
from verify_public_arcade import wait_for_game
from verify_air_hockey import restrict_to_export
from verify_release import free_port, host

PLATFORM = "http://localhost:" + str(int(os.environ.get("JOURNEY_PORT", "8000")))


async def api(page, path, data=None, method="POST"):
    result = await page.evaluate("""async ({path,data,method}) => {
        const csrf = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/)?.[1];
        const r = await fetch('/api/' + path, {method, headers: {'Content-Type':'application/json',
            'X-CSRFToken':csrf}, body: data ? JSON.stringify(data) : undefined});
        if (!r.ok) throw Error(r.status + ' ' + await r.text());
        return r.json();
    }""", {"path": path, "data": data, "method": method})
    return result


async def signup(page, username, password, destination="**/games**"):
    await page.get_by_label("Username").fill(username)
    await page.get_by_label("Password", exact=True).fill(password)
    await page.get_by_label("Email", exact=True).fill(username + "@example.com")
    await page.get_by_role("button", name="Create account", exact=True).click()
    await page.wait_for_url(destination)


@asynccontextmanager
async def agent(page):
    token = (await api(page, "tokens", {"name": "Journey"}))["token"]
    async with httpx2.AsyncClient(headers={"Authorization": "Bearer " + token}, trust_env=False) as http:
        async with streamable_http_client(PLATFORM + "/mcp", http_client=http) as streams:
            async with ClientSession(*streams) as session:
                info = await session.initialize()
                assert "prepare_game_transfer" in info.instructions
                await session.list_tools()
                yield session


async def call(agent, tool_name, **params):
    result = await agent.call_tool(tool_name, params)
    assert not result.is_error, result.content[0].text
    return result.content[0].text


def git(folder, *args, grant=None):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", NO_PROXY="*", no_proxy="*",
               GIT_AUTHOR_NAME="Creator", GIT_AUTHOR_EMAIL="creator@localhost",
               GIT_COMMITTER_NAME="Creator", GIT_COMMITTER_EMAIL="creator@localhost")
    if grant:
        auth = base64.b64encode(("transfer:" + grant["git_password"]).encode()).decode()
        env.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="http.extraHeader",
                   GIT_CONFIG_VALUE_0="Authorization: Basic " + auth)
    return subprocess.run(["git", "-c", "credential.helper=", *args], cwd=folder, env=env, check=True,
                          capture_output=True, text=True).stdout.strip()


async def send(agent, source, checkout, **destination):
    key = str(uuid4())
    params = dict(request_id=key, **destination)
    grant = json.loads(await call(agent, "prepare_game_transfer", **params))
    checkout.mkdir()
    git(checkout, "init", "-q")
    if grant["base"]:
        git(checkout, "fetch", grant["git_url"], grant["base"], grant=grant)
        git(checkout, "checkout", "--detach", "FETCH_HEAD")
    for filename in ("index.html", "cover.png"):
        shutil.copyfile(source / filename, checkout / filename)
    git(checkout, "add", "index.html", "cover.png")
    git(checkout, "commit", "-qm", "Send playable game")
    revision = git(checkout, "rev-parse", "HEAD")
    git(checkout, "push", grant["git_url"], "HEAD:" + grant["ref"], grant=grant)
    receipt = json.loads(await call(agent, "finish_game_transfer", project=grant["project"], request_id=key,
                                    revision=revision))
    assert receipt["revision"] == revision
    assert receipt == json.loads(await call(agent, "prepare_game_transfer", **params))
    # Follow the server's creator instructions before distributing the link.
    async with asyncio.timeout(180):
        while True:
            scan = json.loads(await call(agent, "get_revision_status", project=grant["project"], revision=revision))
            if scan["status"] != "pending":
                assert scan["status"] == "approved", scan["detail"]
                break
            await asyncio.sleep(2)
    return receipt


GAME = """<!doctype html><title>Catch</title><h1>Catch</h1><button>Toss</button><output>ready</output>
<script type="module">
import { joinRoom } from '/_platform/sdk.js';
const room = await joinRoom();
window.room = room;
room.onMessage(data => document.querySelector('output').textContent = data);
document.querySelector('button').onclick = () => room.send('caught');
</script>"""


async def play_handoff(browser, owner, slug, revision, root):
    grant = json.loads(await call(owner, "export_project_handoff", project=slug, checkpoint=revision))
    async with httpx2.AsyncClient(trust_env=False) as http:
        response = await http.get(grant["url"], headers=grant["headers"])
        response.raise_for_status()
    install = root / "independent"
    with ZipFile(BytesIO(response.content)) as backup:
        assert json.loads(backup.read("project.json"))["revision"] == revision
        backup.extract("history.bundle", root)
        with ZipFile(BytesIO(backup.read("game.zip"))) as game:
            game.extractall(install)
    git(root, "clone", "--quiet", "history.bundle", "restored-history")
    assert "Catch together" in git(root / "restored-history", "show", revision + ":index.html")
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    subprocess.run([npm, "ci", "--ignore-scripts", "--no-audit", "--no-fund"], cwd=install, check=True)
    port = free_port()
    origin = f"http://127.0.0.1:{port}"
    with host(["node", "runtime/standalone.mjs"], install, dict(os.environ, HOST="127.0.0.1", PORT=str(port)),
              origin, root / "independent.log"):
        first, second = await browser.new_context(), await browser.new_context()
        denied = []
        try:
            for context in (first, second):
                await restrict_to_export(context, {f"127.0.0.1:{port}"}, denied)
            a, b = await first.new_page(), await second.new_page()
            await asyncio.gather(*(page.goto(origin + "/?room=handoff") for page in (a, b)))
            for page in (a, b):
                await expect(page.get_by_role("heading", name="Catch together")).to_be_visible()
                await wait_for_game(page, "window.room?.players.size === 1")
            for sender, peer in ((a, b), (b, a)):
                await sender.get_by_role("button", name="Toss").click()
                await expect(peer.locator("output")).to_have_text("caught")
            assert not denied, denied
        finally:
            await first.close()
            await second.close()
    print("The two-creators' published game was restored from Git and played from its owner handoff with the workshop blocked.")


async def journey(browser, root):
    owner_context, friend_context = await browser.new_context(), await browser.new_context()
    owner_page, friend_page = await owner_context.new_page(), await friend_context.new_page()
    suffix = secrets.token_hex(4)
    verification_url = PLATFORM + "/account#verify=journey-link"
    await owner_page.goto(verification_url)
    await owner_page.wait_for_url(PLATFORM + "/login?next=%2Faccount#verify=journey-link")
    await owner_page.get_by_role("link", name="Create an account").click()
    await signup(owner_page, "owner" + suffix, secrets.token_urlsafe(18), verification_url)
    confirmation = owner_page.get_by_role("checkbox", name="I accept the publisher terms.")
    await expect(confirmation).not_to_be_checked()
    await owner_page.goto(PLATFORM + "/account")
    await expect(owner_page.get_by_role("button", name="Send verification email")).to_be_visible()
    await owner_page.goto(verification_url)
    await expect(confirmation).to_be_visible()
    folder = root / "plain"
    folder.mkdir()
    (folder / "index.html").write_text(GAME, encoding="utf-8")
    shutil.copyfile(Path(__file__).resolve().parents[1] / "backend/projects/demo_covers/pond.png", folder / "cover.png")
    async with agent(owner_page) as owner:
        first = await send(owner, folder, root / "first-send", new_name="Catch " + suffix, private=True)
        assert not (folder / ".git").exists()
        slug = first["project"]
        await owner_page.goto(f"{PLATFORM}/games/{slug}?tab=settings")
        await expect(owner_page.get_by_label("Only invited people can play")).to_be_checked()
        invite = json.loads(await call(owner, "create_project_invite", project=slug, role="contributor"))
        await friend_page.goto(invite["url"])
        await friend_page.get_by_role("link", name="Make an account to join").click()
        await expect(friend_page.get_by_label("Invite code")).to_have_count(0)
        await signup(friend_page, "friend" + suffix, secrets.token_urlsafe(18))
        assert (await api(friend_page, "projects/" + slug, method="GET"))["role"] == "contributor"

        async with agent(friend_page) as friend:
            denied = await friend.call_tool("update_game_page", {"project": slug, "name": "Unauthorized edit"})
            assert denied.is_error
            # A separate local repo with a pre-existing remote and an uncommitted change.
            git(folder, "init", "-q")
            git(folder, "add", "index.html")
            git(folder, "commit", "-qm", "Local history")
            git(folder, "remote", "add", "origin", "../original.git")
            (folder / "index.html").write_text(GAME.replace("<h1>Catch", "<h1>Catch together"), encoding="utf-8")
            before = [git(folder, *args) for args in (("status", "--porcelain"), ("rev-parse", "HEAD"), ("remote", "-v"))]
            (folder / "index.html").write_text(GAME.replace("<h1>Catch", "<h1>Catch practice"), encoding="utf-8")
            first_offer = await send(friend, folder, root / "practice-send", project=slug)
            await owner_page.get_by_role("tab", name="Proposals").click()
            await owner_page.get_by_role("button", name="What changed").click()
            await expect(owner_page.locator(".diff")).to_contain_text("Catch practice")
            (folder / "index.html").write_text(GAME.replace("<h1>Catch", "<h1>Catch together"), encoding="utf-8")
            sent = await send(friend, folder, root / "friend-send", project=slug)
            stale = await call(owner, "accept_proposal", project=slug, proposal=first_offer["proposal"]["id"],
                               revision=first_offer["revision"])
            assert "Catch together" in stale and sent["revision"] in stale
            await expect(owner_page.get_by_text("The contributor updated this proposal.")).to_be_visible(timeout=12000)
            await expect(owner_page.get_by_role("button", name="Add to game")).to_be_disabled()

            assert before == [git(folder, *args) for args in (("status", "--porcelain"), ("rev-parse", "HEAD"), ("remote", "-v"))]
            assert sent["proposal"]["revision"] == sent["revision"]

        room = sent["room_url"]
        outsider = await browser.new_page()
        await outsider.goto(room)
        await expect(outsider.get_by_role("heading", name="Sign in")).to_be_visible()
        await outsider.close()
        a, b = await owner_page.context.new_page(), await friend_page.context.new_page()
        await asyncio.gather(a.goto(room), b.goto(room))
        for page in (a, b):
            await expect(page.get_by_role("heading", name="Catch together")).to_be_visible()
            await wait_for_game(page, "window.room?.players.size === 1")
            assert page.url == room
        await a.get_by_role("button", name="Toss").click()
        await expect(b.locator("output")).to_have_text("caught")
        await b.get_by_role("button", name="Toss").click()
        await expect(a.locator("output")).to_have_text("caught")
        proposals = json.loads(await call(owner, "list_proposals", project=slug))
        assert proposals[0]["revision"] == sent["revision"]
        await owner_page.get_by_role("button", name="Use this revision for approval").click()
        await expect(owner_page.locator(".diff")).to_contain_text("Catch together")
        await owner_page.get_by_role("button", name="Add to game").click()
        await expect(owner_page.get_by_text("Added to the game.", exact=True)).to_be_visible()
        checkpoints = json.loads(await call(owner, "list_checkpoints", project=slug))
        assert not any(cp["published"] for cp in checkpoints)
        await call(owner, "publish_version", project=slug, checkpoint=checkpoints[0]["id"])
        detail = await api(owner_page, "projects/" + slug, method="GET")
        await b.goto(detail["published_url"])
        await expect(b.get_by_role("heading", name="Catch together")).to_be_visible()
        page_data = json.loads(await call(owner, "update_game_page", project=slug, name="Catch " + suffix,
                                          private=False, description="A two-player catch game.", about="Play on ice.",
                                          how_to_play="Press Toss.", player_mode="multiplayer", listed=True))
        assert page_data["listed_in_arcade"] and page_data["game_page_url"]
        revision = page_data["published_revision"]
        assert revision.startswith(checkpoints[0]["id"])
        await play_handoff(browser, owner, slug, revision, root)
        await b.goto(page_data["game_page_url"])
        await expect(b.get_by_text("Play on ice.", exact=True)).to_be_visible()
        await call(owner, "update_game_page", project=slug, description="A new description.", cover_path="cover.png")
        await b.reload()
        # The platform's page policy forbids evaluating strings, which rules out wait_for_function here.
        cover = b.locator(".game-info__cover img")
        await cover.wait_for()
        assert await cover.evaluate("img => img.decode().then(() => img.naturalWidth > 0)")
        reread = json.loads(await call(owner, "get_game_page", project=slug))
        assert reread["about"] == "Play on ice." and reread["published_revision"] == revision
        await owner_page.goto(f"{PLATFORM}/games/{slug}")
        await owner_page.get_by_role("link", name="index.html").click()
        await expect(owner_page.locator(".source-code")).to_contain_text("<h1>Catch together")
        await owner_page.get_by_role("tab", name="Game page").click()
        await owner_page.get_by_label("About the game", exact=True).fill("Play in the evening.")
        await expect(owner_page.get_by_label("Game page preview")).to_contain_text("Play in the evening.")
        await owner_page.get_by_role("button", name="Save game page").click()
        await expect(owner_page.get_by_text("Game page saved.", exact=True)).to_be_visible()
        updated = json.loads(await call(owner, "update_game_page", project=slug, listed=False))
        assert updated["about"] == "Play in the evening." and updated["description"] == "A new description."
        assert not updated["listed_in_arcade"] and updated["published_revision"] == revision
        await call(owner, "unpublish_version", project=slug)
        unpublished = json.loads(await call(owner, "get_game_page", project=slug))
        assert unpublished["published_revision"] is None and unpublished["game_page_url"] is None
        print("Passed: plain folder, preserved existing Git checkout, two MCP clients, retry receipts, invite-based project joining,"
              " private play, two-browser room, code browsing, live page editing and the MCP release lifecycle.")


async def main():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
        async with async_playwright() as driver:
            browser = await driver.chromium.launch(channel=os.environ.get("JOURNEY_BROWSER") or None)
            try:
                await journey(browser, Path(work))
            finally:
                await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
