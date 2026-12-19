"""Run the browser journey on a disposable Django test database."""

import os
import runpy
from unittest.mock import patch

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from playwright.sync_api import sync_playwright

from buyerrehearsal.models import Practice


class StudioTest(StaticLiveServerTestCase):
    def test_journey(self):
        with patch.dict(os.environ, {"PRACTICE_URL": self.live_server_url}):
            runpy.run_module("tools.browser_check", run_name="__main__")

    def test_trivial_speech_is_not_a_turn(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                channel="chrome",
                args=[
                    "--use-fake-device-for-media-stream",
                    "--use-fake-ui-for-media-stream",
                    "--enable-unsafe-swiftshader",
                ],
            )
            page = browser.new_page()
            page.add_init_script("""
              window.instances = [];
              window.SpeechRecognition = class {
                start(){ instances.push(this); this.running = true }
                abort(){ this.running = false }
                result(transcript){
                  this.onresult({resultIndex:0, results:[{0:{transcript}, isFinal:true}]})
                }
              }
              speechSynthesis.speak = utterance => { utterance.onstart?.(); setTimeout(() => utterance.onend?.(), 40) }
            """)
            page.goto(self.live_server_url + "/#studio")
            page.locator("#audio-only").click()
            page.locator("#start").wait_for(state="visible")
            page.locator("#speech").check()
            page.locator("#start").click()
            page.wait_for_function("instances.length > 0")
            page.wait_for_function("document.querySelector('#status').textContent.includes('Your turn')")
            prompt = page.locator("#prompt").inner_text()
            page.evaluate("instances[0].result('HI')")
            page.wait_for_timeout(4000)
            self.assertEqual(page.locator("#prompt").inner_text(), prompt)
            self.assertEqual(page.locator(".segment-live.learner").count(), 0)
            self.assertNotIn("HI", page.locator("#live-transcript").inner_text())
            browser.close()

    def test_speech_lifecycle(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                channel="chrome",
                args=[
                    "--use-fake-device-for-media-stream",
                    "--use-fake-ui-for-media-stream",
                    "--enable-unsafe-swiftshader",
                ],
            )
            page = browser.new_page()
            page.on("dialog", lambda dialog: dialog.accept())
            issues = []
            page.on("pageerror", lambda error: issues.append(str(error)))
            page.add_init_script("""
              window.instances = [];
              window.SpeechRecognition = class {
                start(){ instances.push(this); this.running = true }
                abort(){ this.running = false }
                result(transcript){
                  this.onresult({resultIndex:0, results:[{0:{transcript}, isFinal:true}]})
                }
              }
              speechSynthesis.speak = utterance => { utterance.onstart?.(); setTimeout(() => utterance.onend?.(), 40) }
            """)
            page.goto(self.live_server_url + "/#studio")
            page.locator("#analysis").check()
            page.locator("#save-text").check()
            page.locator("#speech").check()
            page.locator("#preview").click()
            page.locator("#start").click()
            page.wait_for_function("instances.length > 0 && document.querySelector('#interrupt').hidden")
            page.evaluate("instances[0].result('For example, we can send a pilot plan.')")
            page.wait_for_function("document.querySelector('#live-transcript').innerText.includes('pilot plan')")
            page.locator("#mute").click()
            page.locator("#speech").uncheck()
            page.locator("#speech").check()
            self.assertEqual(page.evaluate("instances.length"), 1)
            page.locator("#mute").click()
            self.assertEqual(page.evaluate("instances.length"), 2)
            page.evaluate("instances[0].onend(); instances[0].result('old transcript')")
            page.wait_for_function("document.querySelector('#timer').textContent >= '00:02'")
            self.assertEqual(
                page.locator("#live-transcript").inner_text().count("pilot plan"),
                1,
            )
            page.evaluate("instances[1].result('Um, for example we can schedule a pilot.')")
            page.wait_for_timeout(500)
            page.locator("#end").click()
            page.locator(".report-card").wait_for()
            self.assertFalse(issues)
            browser.close()
        practice = Practice.objects.get()
        report = practice.report
        counts = practice.analysis["metrics"]
        self.assertEqual(counts["fillers"], 1)
        self.assertEqual(counts["examples"], 2)
        self.assertEqual(counts["actions"], 2)
        self.assertTrue(report["segments"])
        self.assertTrue(all("start_ms" in segment for segment in report["segments"]))