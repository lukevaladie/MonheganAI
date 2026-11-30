"""Run against a disposable local deployment seeded with manage.py demo. Requires Playwright."""
import asyncio
import os
import time
from datetime import datetime, timedelta, timezone

from playwright.async_api import async_playwright, expect

PLATFORM = "http://localhost:" + str(int(os.environ.get("JOURNEY_PORT", 8000)))


async def counts(page):
    response = await page.request.get(PLATFORM + "/api/arcade")
    assert response.ok, response.status
    return {game["slug"]: game["plays"] for game in await response.json()}


async def expect_count(page, slug, expected):
    deadline = time.monotonic() + 10
    while True:
        actual = (await counts(page))[slug]
        if actual == expected:
            return
        assert time.monotonic() < deadline, (slug, expected, actual)
        await asyncio.sleep(0.1)


async def wait_for_game(page, expression, arg=None):
    # Poll from the driver. Playwright's in-page waiting helper compiles its
    # predicate with eval, which the hosted game's browser policy disallows.
    async with asyncio.timeout(15):
        while not await page.evaluate(expression, arg):
            await asyncio.sleep(0.1)


async def move(page, x, y):
    await page.mouse.move(320, 180)
    await page.mouse.down()
    await page.mouse.move(x, y, steps=3)
    await page.mouse.up()


async def see_peer_at(page, x, y):
    # The local square is orange. A saturated peer-colored pixel at the destination
    # verifies the demo rendered the other guest's actual movement over the relay.
    await wait_for_game(page, """([x,y]) => {
        const [r,g,b] = document.querySelector('canvas').getContext('2d').getImageData(x,y,1,1).data;
        return Math.max(r,g,b) - Math.min(r,g,b) > 90 && !(r === 255 && g === 138 && b === 31);
    }""", arg=[x, y])


async def play(browser):
    first, second = [await browser.new_context(viewport={"width": 640, "height": 360}) for _ in range(2)]
    a, b = await first.new_page(), await second.new_page()
    before = await counts(a)
    await asyncio.gather(a.goto(PLATFORM), b.goto(PLATFORM))
    for page in (a, b):
        await page.get_by_role("link", name="Arcade", exact=True).first.click()
        await expect(page.get_by_role("heading", name="Arcade", exact=True)).to_be_visible()
        card = page.get_by_role("listitem").filter(has=page.get_by_role("heading", name="Shared Pond"))
        await expect(card.get_by_text("Multiplayer", exact=True)).to_be_visible()
        await expect(card.get_by_text("By demo")).to_be_visible()
        await expect(page.get_by_role("heading", name="Puffin Dash")).to_be_visible()
        covers = page.locator(".arcade__cover")
        await expect(covers).to_have_count(2)
        for image in await covers.all():
            await image.scroll_into_view_if_needed()
            assert await image.evaluate("img => img.decode().then(() => img.naturalWidth > 0)")
        await card.get_by_role("link", name="Shared Pond").click()
        await expect(page.get_by_role("heading", name="How to play")).to_be_visible()
        await expect(page.get_by_role("link", name="Play", exact=True)).to_be_visible()
        await expect(page.get_by_role("button", name="Play together")).to_have_count(0)
    assert (await counts(a)) == before
    await asyncio.gather(*(page.get_by_role("link", name="Play", exact=True).click() for page in (a, b)))
    for page in (a, b):
        await wait_for_game(page, "document.querySelector('#pond')?.width === innerWidth")
        identity = await page.evaluate("""async () => {
            const sdk = await import('/_platform/sdk.js');
            return [await sdk.getEnvironment(), (await sdk.getPlayer()).guest]
        }""")
        assert identity == ["live", True]
    assert (await counts(a)) == before
    await move(a, 135, 260)
    await see_peer_at(b, 135, 260)
    await expect_count(a, "pond", before["pond"] + 1)
    await move(b, 510, 95)
    await see_peer_at(a, 510, 95)
    await expect_count(b, "pond", before["pond"] + 2)

    await a.reload()
    await wait_for_game(a, "document.querySelector('#pond')?.width === innerWidth")
    async with a.expect_response(lambda r: r.url.endswith("/_platform/play") and r.status == 204):
        await move(a, 190, 235)
    await see_peer_at(b, 190, 235)
    await expect_count(b, "pond", before["pond"] + 2)
    print("Two signed-out guests discovered Shared Pond, shared a room, exchanged moves, and generated two plays even after refresh.")

    # Puffin Dash uses no SDK. Open its stable link directly in two tabs of one browser.
    await b.goto(PLATFORM + "/arcade")
    solo = b.get_by_role("listitem").filter(has=b.get_by_role("heading", name="Puffin Dash"))
    await expect(solo.get_by_text("Singleplayer", exact=True)).to_be_visible()
    await solo.get_by_role("link", name="Puffin Dash").click()
    url = await b.get_by_role("link", name="Play", exact=True).get_attribute("href")
    extra = await second.new_page()
    await asyncio.gather(b.goto(url), extra.goto(url))
    await b.keyboard.press("F5")
    await b.keyboard.press("Control+r")
    await b.reload()
    await expect_count(b, "puffin-dash", before["puffin-dash"])
    async with b.expect_response(lambda r: r.url.endswith("/_platform/play") and r.status == 204):
        async with extra.expect_response(lambda r: r.url.endswith("/_platform/play") and r.status == 204):
            await asyncio.gather(b.keyboard.press("ArrowLeft"), extra.keyboard.press("ArrowRight"))
    await expect_count(b, "puffin-dash", before["puffin-dash"] + 1)
    await b.clock.set_fixed_time(datetime.now(timezone.utc) + timedelta(minutes=31))
    async with b.expect_response(lambda r: r.url.endswith("/_platform/play") and r.status == 204):
        await b.keyboard.press("ArrowLeft")
    await expect_count(b, "puffin-dash", before["puffin-dash"] + 2)
    print("Direct non-SDK play, simultaneous tabs, and a new session after 31 idle minutes produced the expected totals.")

    await b.goto(PLATFORM + "/arcade")
    for name, slug in [("Shared Pond", "pond"), ("Puffin Dash", "puffin-dash")]:
        card = b.get_by_role("listitem").filter(has=b.get_by_role("heading", name=name))
        await expect(card.get_by_text(f"{before[slug] + 2:,} plays", exact=True)).to_be_visible()
    await first.close()
    await second.close()


async def main():
    async with async_playwright() as driver:
        browser = await driver.chromium.launch(channel=os.environ.get("JOURNEY_BROWSER") or None)
        try:
            await play(browser)
        finally:
            await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
