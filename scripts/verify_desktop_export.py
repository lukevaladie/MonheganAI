"""Verify actual Windows game ZIPs with Python Playwright and the packaged Chromium runtime."""
import argparse
import asyncio
import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.request import urlopen
from websockets.asyncio.client import connect
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

from playwright.async_api import async_playwright, expect

from verify_air_hockey import move_to_top


def unpack(archive, install):
    with ZipFile(archive) as bundle:
        for entry in bundle.infolist():
            if not (install / entry.filename).resolve().is_relative_to(install):
                raise ValueError(f"Unexpected path in the game ZIP: {entry.filename}")
            # Chromium's helper processes can briefly retain an executable or DLL
            # after its last native window has closed on Windows.
            deadline = time.monotonic() + 8
            while True:
                try:
                    bundle.extract(entry, install)
                    break
                except PermissionError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(.15)
        executables = [install / name for name in bundle.namelist() if Path(name).name == "Game.exe"]
        if len(executables) != 1:
            raise ValueError("The package must contain one Game.exe.")
        return executables[0]


def child_environment(profile):
    keep = ("SystemRoot", "WINDIR", "COMSPEC", "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "OS")
    env = {key: os.environ[key] for key in keep if key in os.environ}
    for key, suffix in (("APPDATA", "Roaming"), ("LOCALAPPDATA", "Local"), ("TEMP", "Temp"), ("TMP", "Temp")):
        directory = profile / suffix
        directory.mkdir(parents=True, exist_ok=True)
        env[key] = str(directory)
    env["USERPROFILE"] = str(profile)
    env["PATH"] = str(Path(env["SystemRoot"]) / "System32")
    assert shutil.which("node", path=env["PATH"]) is None
    return env


@asynccontextmanager
async def rejecting_proxy():
    attempts = []

    async def reject(reader, writer):
        try:
            line = await asyncio.wait_for(reader.readline(), 3)
            if line:
                attempts.append(line.decode("ascii", "replace").split(" ", 2)[0])
            writer.write(b"HTTP/1.1 503 Offline test\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            await writer.drain()
        except (OSError, TimeoutError):
            pass
        finally:
            writer.close()

    listener = await asyncio.start_server(reject, "127.0.0.1", 0)
    async with listener:
        yield f"http://127.0.0.1:{listener.sockets[0].getsockname()[1]}", attempts


async def window_at(browser, origin):
    async with asyncio.timeout(20):
        while True:
            for context in browser.contexts:
                for page in context.pages:
                    url = urlsplit(page.url)
                    if not page.is_closed() and f"{url.scheme}://{url.netloc}" == origin:
                        return page
            await asyncio.sleep(.1)


@asynccontextmanager
async def launch(chromium, executable, profile, proxy, *, online=None, spki=None):
    env = child_environment(profile)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    # A rejecting process-local proxy and an empty host-resolution map also
    # cover requests made before the test attaches to Chromium.
    options = [
        str(executable), f"--remote-debugging-port={port}", "--remote-debugging-address=127.0.0.1",
        "--disable-background-networking", f"--proxy-server={proxy}",
        "--proxy-bypass-list=<-loopback>" + (";" + urlsplit(online).netloc if online else ""),
    ]
    inspector = None
    if online:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            inspector = probe.getsockname()[1]
        options.append(f"--inspect=127.0.0.1:{inspector}")
    if not online:
        options.append("--host-resolver-rules=MAP * ~NOTFOUND")
    if spki:
        options.append("--ignore-certificate-errors-spki-list=" + spki)
    proc = subprocess.Popen(options, cwd=executable.parent, env=env, creationflags=subprocess.CREATE_NO_WINDOW)
    browser = None
    try:
        async with asyncio.timeout(25):
            while not browser:
                if proc.poll() is not None:
                    raise RuntimeError(f"Game.exe exited before opening its window ({proc.returncode}).")
                try:
                    reader, writer = await asyncio.open_connection("127.0.0.1", port)
                except OSError:
                    await asyncio.sleep(.1)
                    continue
                writer.close()
                await writer.wait_closed()
                browser = await chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
        yield browser, await window_at(browser, "game://play"), inspector
    finally:
        if browser and browser.is_connected():
            for context in browser.contexts:
                for page in context.pages:
                    if not page.is_closed():
                        try:
                            await page.close()
                        except Exception:
                            pass  # Closing the last native window exits the whole application.
        try:
            await asyncio.to_thread(proc.wait, timeout=8)
        except subprocess.TimeoutExpired:
            proc.terminate()
            await asyncio.to_thread(proc.wait, timeout=8)


async def solo(chromium, root, args):
    install, profile = root / "Installed game", root / "Player"
    first = unpack(args.first, install)
    async with rejecting_proxy() as (proxy, attempts):
        async with launch(chromium, first, profile, proxy) as (_, page, _):
            await expect(page.get_by_text("Edition 1", exact=True)).to_be_visible()
            await expect(page.locator("#count")).to_have_text("0")
            for total in range(1, 4):
                await page.get_by_role("button", name="Light a lantern").click()
                await expect(page.locator("#count")).to_have_text(str(total))
        # Players extract an upgrade to a fresh folder while reusing their Windows profile.
        upgraded = unpack(args.upgrade, root / "Upgraded game")
        async with launch(chromium, upgraded, profile, proxy) as (_, page, _):
            await expect(page.get_by_text("Edition 2", exact=True)).to_be_visible()
            await expect(page.locator("#count")).to_have_text("3")
            await page.get_by_role("button", name="Light a lantern").click()
            await expect(page.locator("#count")).to_have_text("4")
        saves = profile / "Roaming" / "MonheganAI" / "Games"
        assert saves.is_dir() and any(saves.iterdir()), "The test profile did not receive the game's save data."
        print(f"The packaged Game.exe ran without Node on PATH. Edition 2 resumed three lanterns and saved a fourth. "
              f"The blocking proxy allowed zero requests ({len(attempts)} attempted).")


async def choose_game_menu(port, label):
    # Trigger the installed shell's real native menu handler without sending global
    # keystrokes to the person running the test. The test launcher owns this inspector.
    with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=5) as response:
        target = json.load(response)[0]["webSocketDebuggerUrl"]
    expression = """(() => {
        const {Menu, BrowserWindow} = process.getBuiltinModule('module').createRequire(process.cwd() + '/qa.cjs')('electron');
        const menu = Menu.getApplicationMenu().items.find(item => item.label === 'Game');
        const action = menu.submenu.items.find(item => item.label === LABEL);
        if (!action || !action.enabled) throw Error('Game menu item unavailable');
        action.click(action, BrowserWindow.getAllWindows()[0]);
        return true;
    })()""".replace("LABEL", json.dumps(label))
    async with asyncio.timeout(12), connect(target, proxy=None) as connection:
        await connection.send(json.dumps({"id": 1, "method": "Runtime.evaluate",
                                         "params": {"expression": expression, "returnByValue": True}}))
        while True:
            message = json.loads(await connection.recv())
            if message.get("id") == 1:
                assert message.get("result", {}).get("result", {}).get("value") is True, message
                return


async def match(chromium, root, args):
    game = unpack(args.game, root / "Air Hockey")
    profile = root / "Player"
    async with rejecting_proxy() as (proxy, attempts):
        async with launch(chromium, game, profile, proxy, online=args.origin, spki=args.spki) as (desktop, red, inspector):
            await expect(red.get_by_role("heading", name="Air Hockey")).to_be_visible()
            await move_to_top(red, red, "red")
            await red.bring_to_front()
            await choose_game_menu(inspector, "Play online")
            red = await window_at(desktop, args.origin)
            await expect(red.get_by_role("heading", name="Air Hockey")).to_be_visible()
            assert parse_qs(urlsplit(red.url).query).get("release"), "Online mode did not pin the target release."
            await red.get_by_role("button", name="Invite a player").click()
            await expect(red.get_by_role("status")).to_contain_text("You are red", timeout=15000)
            link = await red.get_by_label("Room link").input_value()
            assert parse_qs(urlsplit(link).query).get("room")
            peer = await chromium.connect_over_cdp(args.peer_cdp)
            peer_context = await peer.new_context(viewport={"width": 880, "height": 640})
            try:
                blue = await peer_context.new_page()
                await blue.goto(link)
                await expect(blue.get_by_role("status")).to_contain_text("You are blue", timeout=15000)
                await move_to_top(red, blue, "red")
                await move_to_top(blue, red, "blue")
                async with asyncio.timeout(30):
                    while True:
                        a, b = await asyncio.gather(*(
                            page.locator(".scoreboard b").all_text_contents() for page in (red, blue)
                        ))
                        if a == b and any(int(v) > 0 for v in a):
                            break
                        await asyncio.sleep(.1)
                os_name = await blue.evaluate("navigator.platform")
                print(f"Game.exe and the {os_name} browser saw both paddles move and the same score {a}.")
                await red.bring_to_front()
                await choose_game_menu(inspector, "Play offline")
                offline = await window_at(desktop, "game://play")
                await expect(offline.get_by_role("status")).to_contain_text("computer")
                print(f"The native offline action returned to solo play. Other destinations were blocked "
                      f"({len(attempts)} proxy attempts).")
            finally:
                await peer_context.close()


async def main(args):
    if os.name != "nt":
        raise SystemExit("Run this test on Windows.")
    with tempfile.TemporaryDirectory(prefix="monhegan-desktop-qa-", ignore_cleanup_errors=True) as work:
        async with async_playwright() as driver:
            await args.check(driver.chromium, Path(work), args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    offline = commands.add_parser("solo", help="Install and upgrade the two desktop-save fixture exports.")
    offline.add_argument("first", type=Path)
    offline.add_argument("upgrade", type=Path)
    offline.set_defaults(check=solo)
    online = commands.add_parser("match", help="Play the exported air hockey game against a remote Chromium process.")
    online.add_argument("game", type=Path)
    online.add_argument("--origin", required=True, help="Configured HTTPS origin, without a trailing slash.")
    online.add_argument("--peer-cdp", required=True, help="CDP endpoint of the second browser.")
    online.add_argument("--spki", help="Trust only this test certificate's public key for the local TLS host.")
    online.set_defaults(check=match)
    asyncio.run(main(parser.parse_args()))
