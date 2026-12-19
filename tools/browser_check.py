"""Browser smoke journey used by tools.studio_check and manually.

Requires the Django development server or a live-server test on PRACTICE_URL.
It deliberately uses the local rules engine and fake media devices.
"""

import os
from pathlib import Path

from playwright.sync_api import sync_playwright

out = Path(".local")
out.mkdir(exist_ok=True)
url = os.getenv("PRACTICE_URL", "http://127.0.0.1:8000")

with sync_playwright() as pw:
    browser = pw.chromium.launch(
        channel="chrome",
        args=[
            "--use-fake-device-for-media-stream",
            "--use-fake-ui-for-media-stream",
            "--enable-unsafe-swiftshader",
        ],
    )
    page = browser.new_page(viewport={"width": 1440, "height": 975})
    page.set_default_timeout(15000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    page.on("response", lambda response: errors.append(f"{response.status} {response.url}") if response.status >= 400 else None)
    page.goto(url, wait_until="networkidle")
    page.locator(".hero").wait_for()
    page.locator(".assistant-stage").wait_for()
    page.evaluate("document.fonts.ready")
    page.screenshot(path=str(out / "home.png"))
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(600)
    page.screenshot(path=str(out / "mobile.png"))
    page.set_viewport_size({"width": 1440, "height": 975})
    page.locator(".hero .primary").click()
    page.locator("#brief").wait_for()
    page.locator("#brief button[type=submit]").click()
    page.locator("#say").wait_for()
    for line in [
        "We help teams cut supplier onboarding in half. For example, three teams renewed after a two-week pilot.",
        "Could you tell me what the board cares about most?",
        "We can send a written pilot scope on Friday and I will own the follow-up.",
        "I will send the cohort metrics on Friday and copy your associate.",
    ]:
        page.locator("#say-input").fill(line)
        page.locator("#say button[type=submit]").click()
        page.wait_for_timeout(450)
    page.locator(".debrief").wait_for()
    assert "specific action" in page.locator(".debrief").inner_text()
    page.screenshot(path=str(out / "debrief.png"))
    print("scenario OK")
    page.goto(url + "/#lesson/0", wait_until="networkidle")
    page.locator(".option").first.wait_for()
    page.locator(".option").nth(1).click()
    page.locator("#submit").click()
    page.locator(".feedback").wait_for()
    print("lesson OK")
    page.goto(url + "/#write", wait_until="networkidle")
    page.locator("textarea[name=text]").fill("For example, we can send a pilot plan. Could we review it on Friday?")
    page.locator("#write-form button[type=submit]").click()
    page.locator(".report-card").wait_for()
    print("text debrief OK")
    page.screenshot(path=str(out / "report.png"))
    if errors:
        print("BROWSER ISSUES", errors[:8])
    browser.close()