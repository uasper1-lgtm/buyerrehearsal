"""Run via manage.py test tools.call_check using a disposable database."""
from datetime import timedelta

from django.contrib.auth.models import User
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client
from django.utils.timezone import now
from playwright.sync_api import sync_playwright

from buyerrehearsal.models import Coach, Meeting, Profile, Slot


class VideoCallTest(StaticLiveServerTestCase):
    def test_connections(self):
        people=[User.objects.create_user(name) for name in ("coach","student")]
        for u in people:
            Profile.objects.create(user=u)
        coach=Coach.objects.create(user=people[0],name="Practice coach",approved=True)
        slot=Slot.objects.create(coach=coach,start=now()+timedelta(minutes=3))
        m=Meeting.objects.create(slot=slot,student=people[1],state="confirmed",expires=now())
        cookies=[]
        for user in people:
            c=Client()
            c.force_login(user)
            cookies.append(c.cookies["sessionid"].value)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel="chrome",args=["--use-fake-device-for-media-stream","--use-fake-ui-for-media-stream"])
            pages=[]
            for cookie in cookies:
                page=browser.new_page()
                page.context.add_cookies([{"name":"sessionid","value":cookie,"url":self.live_server_url}])
                page.on("pageerror",lambda e: print("ERROR",ascii(str(e))))
                page.goto(f"{self.live_server_url}/#live/{m.pk}")
                page.locator("#preview").click()
                page.locator("#start").click()
                pages.append(page)
            for page in pages:
                page.wait_for_function("document.querySelector('#remote').videoWidth>0",timeout=20000)
                self.assertEqual(page.locator("#remote").evaluate("v=>v.srcObject.getAudioTracks().length"),1)
            browser.close()
