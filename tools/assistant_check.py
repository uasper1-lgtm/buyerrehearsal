"""Browser check for the 3D helper and its honest 2D fallback.

Run against a local server: python tools/assistant_check.py
"""

import os
from pathlib import Path

from playwright.sync_api import sync_playwright

out = Path(".local")
out.mkdir(exist_ok=True)
url = os.getenv("PRACTICE_URL", "http://127.0.0.1:8000")

with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome", args=["--enable-unsafe-swiftshader"])
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(url, wait_until="networkidle")
    page.locator(".assistant-canvas").wait_for()
    page.locator("[data-assistant=gesture]").click()
    page.wait_for_function(
        "document.querySelector('.assistant-stage').dataset.state === 'gesture'",
        timeout=15000,
    )
    page.locator(".assistant-stage").screenshot(path=str(out / "assistant-gesture.png"))
    print("3D gesture OK")
    browser.close()

with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome", args=["--disable-webgl", "--disable-webgl2"])
    page = browser.new_page()
    page.goto(url, wait_until="networkidle")
    page.locator(".assistant-fallback").wait_for()
    assert page.locator(".assistant-canvas").count() == 0
    print("2D fallback OK")
    browser.close()

if errors:
    print("BROWSER ISSUES", errors[:5])