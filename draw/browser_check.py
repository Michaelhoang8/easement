"""Draws a power line like a person would, on a computer and on a phone.

python draw/browser_check.py site/draw.html
FILM=docs/media/draw.webp python draw/browser_check.py site/draw.html
"""

import io
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

url = Path(sys.argv[1]).resolve().as_uri()


def corners(page, step):
    """The computer's own line, thinned out, in page pixels."""
    page.evaluate("document.getElementById('map').scrollIntoView({block: 'start', behavior: 'instant'})")
    return page.evaluate("""n => { const b = document.getElementById('map').getBoundingClientRect(), u = b.width / game.g.cols, l = game.ideal('engineering').line;
      return l.filter((_, i) => i % n === 0 || i === l.length - 1).map(([x, y]) => [b.left + x * u, b.top + y * u]) }""", step)


def look(page, width):
    wrong = []
    page.on("pageerror", lambda e: wrong.append(str(e)))
    page.goto(url)
    page.wait_for_function("globalThis.game")
    line = corners(page, 4)
    page.mouse.move(*line[0])
    page.mouse.down()
    for x, y in line[1:]:
        page.mouse.move(x, y, steps=2)
    assert "Keep going" in page.inner_text("#verdict") or "closed" in page.inner_text("#verdict") or "harder" in page.inner_text("#verdict"), page.inner_text("#verdict")
    page.mouse.up()
    assert "harder on the ground" in page.inner_text("#verdict") or "matched" in page.inner_text("#verdict"), page.inner_text("#verdict")
    page.click("#show")
    for i in range(3):
        page.locator("#view span").nth(i).click()
    page.click("#undo")
    assert "computer's line" in page.inner_text("#verdict")
    page.click("#again")
    page.focus("#map")
    for _ in range(6):
        page.keyboard.press("ArrowUp")
    assert "Keep going" in page.inner_text("#verdict") and "km" in page.inner_text("#rows")
    page.evaluate("game.set([[game.B]])")  # straight there, through closed ground
    assert "can't build" in page.inner_text("#verdict")
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    assert not wrong, wrong


def film(browser, path):
    from PIL import Image

    frames, page = [], browser.new_page(viewport={"width": 1240, "height": 1090})

    def shoot(n, wait=30):
        for _ in range(n):
            frames.append(Image.open(io.BytesIO(page.screenshot(type="jpeg", quality=92))).convert("RGB").resize((860, 756)))
            page.wait_for_timeout(wait)

    page.goto(url)
    page.wait_for_function("globalThis.game")
    shoot(5)
    page.evaluate("document.querySelector('.work').scrollIntoView({behavior: 'instant'})")
    shoot(4)
    b, u = page.evaluate("(() => { const b = document.getElementById('map').getBoundingClientRect(); return [b.left, b.top] })()"), page.evaluate("document.getElementById('map').clientWidth / game.g.cols")
    line = [(b[0] + x * u, b[1] + y * u) for x, y in ((138.5, 281.5), (122, 262), (115, 235), (112, 214), (99, 196), (88, 172), (82, 146), (88, 128), (80, 108), (84, 84), (93.5, 45.5))]
    page.mouse.move(*line[0])
    page.mouse.down()
    for (x0, y0), (x1, y1) in zip(line, line[1:]):
        for k in range(1, 4):
            page.mouse.move(x0 + (x1 - x0) * k / 3, y0 + (y1 - y0) * k / 3, steps=3)
            shoot(1, 5)
    page.mouse.up()
    shoot(8)
    page.click("#show")
    shoot(9)
    for i in (1, 2):
        page.locator("#view span").nth(i).click()
        shoot(8)
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=[130] * (len(frames) - 1) + [2600], loop=0, quality=52, method=5)
    print(path, os.path.getsize(path) // 1024, "KB", len(frames), "frames")


with sync_playwright() as p:
    browser = p.chromium.launch()
    for width, height in ((1280, 1100), (390, 844)):
        look(browser.new_page(viewport={"width": width, "height": height}), width)
        print(f"{width} wide: fine")
    if os.environ.get("FILM"):
        film(browser, os.environ["FILM"])
    browser.close()
