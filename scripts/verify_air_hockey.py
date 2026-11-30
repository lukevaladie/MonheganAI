"""Play the Air Hockey example with two independent guests on a local or hosted URL."""
import argparse
import asyncio
import os
from urllib.parse import parse_qs, urlsplit

from playwright.async_api import async_playwright, expect


async def restrict_to_export(context, allowed, denied):
    """Block network access outside the exported web and match service authorities."""
    async def request(route):
        if urlsplit(route.request.url).netloc in allowed:
            await route.continue_()
        else:
            denied.append(urlsplit(route.request.url).netloc)
            await route.abort()

    async def websocket(route):
        if urlsplit(route.url).netloc in allowed:
            route.connect_to_server()
        else:
            denied.append(urlsplit(route.url).netloc)
            await route.close(code=1008, reason="Only the standalone service is available")

    await context.route("**/*", request)
    await context.route_web_socket("**/*", websocket)


async def paddle_row(page, team):
    # Observe the pixels the player actually sees. The mallet caps are distinct
    # solid colors; the table coordinates scale to the canvas's backing store.
    return await page.locator("#ice").evaluate("""(canvas, team) => {
        const red = team === 'red';
        const x = Math.round((red ? 48 : 552) * canvas.width / 600);
        const data = canvas.getContext('2d').getImageData(x, 0, 1, canvas.height).data;
        const color = red ? [250,153,118] : [131,204,220];
        const rows = [];
        for (let i = 0; i < data.length; i += 4) {
            if (color.every((v,k) => data[i+k] === v)) rows.push(i / 4);
        }
        return rows.length ? (rows[0] + rows.at(-1)) * 160 / canvas.height + 5 : null;
    }""", team)


async def move_to_top(controller, observer, team):
    async with asyncio.timeout(8):
        while (before := await paddle_row(observer, team)) is None:
            await asyncio.sleep(.05)
    await controller.keyboard.down("ArrowUp")
    try:
        async with asyncio.timeout(8):
            while True:
                rows = await asyncio.gather(paddle_row(controller, team), paddle_row(observer, team))
                # Park both mallets at the top rail so the initial serve has an open goal.
                if all(row is not None and row < 36 and abs(row - before) > 55 for row in rows):
                    break
                await asyncio.sleep(.05)
    finally:
        await controller.keyboard.up("ArrowUp")


async def verify(url, standalone, relay):
    async with async_playwright() as driver:
        browser = await driver.chromium.launch(channel=os.environ.get("JOURNEY_BROWSER") or None)
        try:
            home = await browser.new_context(viewport={"width": 940, "height": 750})
            away = await browser.new_context(viewport={"width": 390, "height": 844})
            denied = []
            if standalone:
                allowed = {urlsplit(url).netloc}
                if relay:
                    allowed.add(urlsplit(relay).netloc)
                for context in (home, away):
                    await restrict_to_export(context, allowed, denied)
            red = await home.new_page()
            blue = await away.new_page()
            await red.goto(url)
            await expect(red.get_by_role("heading", name="Air Hockey")).to_be_visible()
            await expect(red.get_by_role("status")).to_contain_text("computer")
            await move_to_top(red, red, "red")
            await red.get_by_role("button", name="Invite a player").click()
            await expect(red.get_by_role("status")).to_contain_text("You are red", timeout=15000)
            room_link = await red.get_by_label("Room link").input_value()
            assert parse_qs(urlsplit(room_link).query).get("room")
            await blue.goto(room_link)
            await expect(blue.get_by_role("status")).to_contain_text("You are blue", timeout=15000)
            await expect(blue.get_by_label("Room link")).to_have_value(room_link)
            assert await blue.evaluate("document.documentElement.scrollWidth <= innerWidth")
            await move_to_top(red, blue, "red")
            await move_to_top(blue, red, "blue")
            async with asyncio.timeout(30):
                while True:
                    first, second = await asyncio.gather(
                        red.locator(".scoreboard b").all_text_contents(),
                        blue.locator(".scoreboard b").all_text_contents(),
                    )
                    if first == second and any(int(score) > 0 for score in first):
                        break
                    await asyncio.sleep(.1)
            assert not denied, f"The exported game tried to contact {set(denied)}"
            print(f"Two browsers moved opposite paddles, saw each other's movement and agreed on the score {first}.")
            if standalone:
                print("All HTTP requests and WebSocket connections stayed on the standalone service.")
        finally:
            await browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="Open the game's direct URL without a room query.")
    parser.add_argument("--standalone", action="store_true", help="Allow network access only to the export.")
    parser.add_argument("--relay-origin", help="Allow a separate WebSocket service for a standalone deployment.")
    arguments = parser.parse_args()
    asyncio.run(verify(arguments.url, arguments.standalone, arguments.relay_origin))
