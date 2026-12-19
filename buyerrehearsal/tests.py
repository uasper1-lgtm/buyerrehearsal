import asyncio
import io
import json
import re
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.utils.timezone import now

from . import accounts, ai, analysis, content, i18n, lessons, meetings, rehearsal, transcripts
from .coach import checked, propose
from .models import (
    Coach,
    Exercise,
    Meeting,
    Notice,
    Practice,
    Profile,
    Rehearsal,
    Slot,
    Transcript,
    Usage,
)
from .transport import Event, receive


def make(email="seller@example.com", password="a-long-example-pass", **kwargs):
    user = User.objects.create_user(email, email=email, password=password, **kwargs)
    Profile.objects.create(
        user=user,
        display_name=kwargs.get("display_name", "Seller"),
        language=kwargs.get("language", "en"),
        practice_language=kwargs.get("practice_language", "en"),
        email_normalized=email.lower(),
        email_verified=True,
    )
    return user


def post(client, op, data):
    return client.post("/api/" + op, data=json.dumps(data), content_type="application/json")


class CatalogTests(TestCase):
    def test_locale_parity(self):
        base = set(i18n.catalog("en"))
        for code in i18n.LANGUAGES:
            self.assertEqual(base, set(i18n.catalog(code)), code)
        self.assertEqual(len(content.SCENARIO_IDS), 12)
        self.assertEqual(len(content.LESSONS), 18)

    def test_scenario_content_is_distinct_and_complete(self):
        titles = set()
        for scenario_id in content.SCENARIO_IDS:
            item = content.scenario(scenario_id, "en")
            titles.add(item["title"])
            for field in ("role", "context", "goal", "constraints", "facts", "questions",
                          "opening", "reveal", "pushback", "probe", "objection", "accept",
                          "conditional", "decline", "model", "concerns", "clarifiers", "hedges"):
                self.assertTrue(item[field], f"{scenario_id}.{field}")
            self.assertGreaterEqual(len(item["facts"]), 3)
            self.assertEqual(len(item["questions"]), 3)
            for code in i18n.LANGUAGES:
                translated = content.scenario(scenario_id, code)
                self.assertTrue(translated["title"])
                self.assertEqual(len(translated["model"]), len(item["model"]))
        self.assertEqual(len(titles), 12)

    def test_scenario_translation_parity(self):
        def keys(value, prefix=""):
            result = set()
            for key, item in value.items():
                result.add(prefix + key)
                if isinstance(item, dict):
                    result |= keys(item, prefix + key + ".")
            return result

        base = keys(content.bundle("en"))
        for code in i18n.LANGUAGES:
            self.assertEqual(base, keys(content.bundle(code)), code)

    def test_model_numbers_come_from_facts(self):
        for code in i18n.LANGUAGES:
            for scenario_id in content.SCENARIO_IDS:
                item = content.scenario(scenario_id, code)
                allowed = set(re.findall(r"\d+(?:[.,]\d+)?%?", " ".join(item["facts"])))
                used = set(re.findall(r"\d+(?:[.,]\d+)?%?", " ".join(item["model"])))
                self.assertTrue(used <= allowed, (code, scenario_id, used - allowed))

    def test_chinese_text_metrics_are_not_one_word(self):
        metrics = analysis.text_metrics(
            [{"role": "learner", "text": "我们用物流团队把供应商入驻时间缩短一半。例如三个团队续约。"}],
            30,
            "zh",
        )
        self.assertGreater(metrics["words"], 10)

    def test_lesson_shapes(self):
        for index in range(len(content.LESSONS)):
            lesson = lessons.lesson(index, "en")
            self.assertEqual([task["type"] for task in lesson["items"]],
                             ["choice", "choice", "order", "choice", "text"])
            self.assertTrue(lesson["title"])
            self.assertTrue(lesson["skill_name"])

    def test_all_lessons_can_be_completed(self):
        user = make()
        for index in range(len(content.LESSONS)):
            item = content.scenario(content.LESSONS[index]["scenario"], "en")
            answers = [
                {"choice": item["concern_ok"]},
                {"choice": item["clarifier_ok"]},
                {"order": lessons._expected_order(index, "en")},
                {"choice": item["hedge_ok"]},
                {"text": (" ".join(item["model"][:1]) + " " + item["clarifiers"][item["clarifier_ok"]]) if index >= 12 else " ".join(item["model"])},
            ]
            for step, payload in enumerate(answers):
                result = lessons.submit(user, index, step, payload, f"{index}-{step}", "en")
                self.assertTrue(result["ok"], (index, step, result))
            self.assertTrue(result["done"])
            self.assertEqual(result["progress"]["lessons"][str(index)]["score"], 100)
        self.assertEqual(len(result["progress"]["days"]), 1)


class RehearsalTests(TestCase):
    def setUp(self):
        self.user = make()
        rehearsal.deliver(self.user, "web", "s0", "start", scenario_id="pitch_60", lang="en")

    def test_full_conversation_has_branching_and_agreement(self):
        replies = [
            "We help logistics teams cut onboarding in half. For example, three teams renewed after a two-week pilot.",
            "Could you tell me what the board cares about most?",
            "We can send a written pilot scope on Friday. I will own the follow-up.",
            "I will send the cohort metrics on Friday and copy your associate.",
        ]
        state = {}
        for index, text in enumerate(replies, 1):
            state = rehearsal.deliver(self.user, "web", f"t{index}", "say", text, "pitch_60", lang="en")
        self.assertEqual(state["stage"], "done")
        self.assertEqual(state["outcome"], "accepted")
        self.assertEqual(state["next_step"]["status"], "accepted")
        public = rehearsal.public_chat(state, "en")
        self.assertIn("specific action", public["debrief"]["summary"])
        self.assertTrue(public["debrief"]["strengths"])

    def test_buyer_reacts_to_meaning(self):
        first = rehearsal.deliver(
            self.user, "web", "m1", "say",
            "We are the best product on the market and everyone loves us.", "pitch_60", lang="en"
        )
        self.assertIn("pitch", first["turns"][-1]["text"].lower())
        second = rehearsal.deliver(
            self.user, "web", "m2", "say",
            "What decision would you need to make before a second meeting?", "pitch_60", lang="en"
        )
        self.assertNotEqual(first["turns"][-1]["text"], second["turns"][-1]["text"])

    def test_unsafe_promise_is_flagged(self):
        state = rehearsal.deliver(
            self.user, "web", "p1", "say",
            "We guarantee a 20% discount and free migration.", "pitch_60", lang="en"
        )
        rating = state["attempts"][-1]["rating"]
        self.assertEqual(rating["axes"]["tactics"], "weak")
        self.assertEqual(rating["signals"]["promise_word"], "guarantee")
        state = rehearsal.deliver(self.user, "web", "p1-finish", "finish", scenario_id="pitch_60", lang="en")
        public = rehearsal.public_chat(state, "en")
        self.assertIn("commitment", public["debrief"]["improvements"][0]["title"].lower())

    def test_duplicate_and_isolation(self):
        first = rehearsal.deliver(self.user, "web", "same", "say", "We help teams.", "pitch_60", lang="en")
        again = rehearsal.deliver(self.user, "web", "same", "say", "We help teams.", "pitch_60", lang="en")
        self.assertEqual(first, again)
        other = make("other@example.com")
        rehearsal.deliver(other, "web", "same", "start", scenario_id="pitch_60", lang="en")
        other_state = rehearsal.deliver(other, "web", "same-2", "say", "Different.", "pitch_60", lang="en")
        self.assertNotEqual(other_state, first)
        rehearsal.deliver(other, "web", "other-start", "start", scenario_id="procurement_discount", lang="ru")
        self.assertEqual(Rehearsal.objects.filter(user=other).count(), 1)
        self.assertEqual(Rehearsal.objects.filter(user=self.user).count(), 1)

    def test_retry_once(self):
        rehearsal.deliver(self.user, "web", "r1", "say", "We help teams.", "pitch_60", lang="en")
        rehearsal.deliver(self.user, "web", "r2", "say", "I can send details on Friday.", "pitch_60", lang="en")
        state = rehearsal.deliver(self.user, "web", "r3", "finish", scenario_id="pitch_60", lang="en")
        self.assertEqual(state["stage"], "done")
        replay = rehearsal.deliver(self.user, "web", "r4", "retry", scenario_id="pitch_60", lang="en")
        self.assertTrue(replay["constraint"])
        with self.assertRaises(ValueError):
            rehearsal.deliver(self.user, "web", "r5", "retry", scenario_id="pitch_60", lang="en")

    def test_fact_guard_still_rejects_invented_claims(self):
        state = rehearsal.deliver(
            self.user, "web", "g1", "say", "We may be able to run a two-week pilot.", "pitch_60", lang="en"
        )
        candidate = propose(state)
        candidate["suggestion"] = "We guarantee a two-week pilot."
        self.assertTrue(checked(state, candidate)["ask_back"])

    def test_acp_ack_before_handling(self):
        trace = []
        receive(Event("", "chat", "1", ""), lambda value: trace.append("ack"), lambda event: trace.append("call"))
        self.assertEqual(trace, ["ack"])
        receive(Event("a", "chat", "2", ""), lambda value: trace.append("ack"), lambda event: trace.append("call"))
        self.assertEqual(trace, ["ack", "ack", "call"])

    def test_acp_journey_and_duplicate_delivery(self):
        from .transport import ChatAcknowledgement, ChatMessage, TextContent, receive_acp

        sent = []

        async def send(value):
            sent.append(type(value).model_validate_json(value.model_dump_json()))

        async def run():
            message = ChatMessage(content=[TextContent(text="start pitch_60")])

            async def handle(event):
                self.assertIsInstance(sent[-1], ChatAcknowledgement)
                self.assertEqual(sent[-1].acknowledged_msg_id, message.msg_id)
                return "Ready"

            await receive_acp(message, str(self.user.pk), "acp-one", send, handle)
            self.assertEqual(sent[-1].text(), "Ready")

        asyncio.run(run())
        rehearsal.deliver(self.user, "acp:acp-one", "start", "start", scenario_id="pitch_60", lang="en")
        with patch("buyerrehearsal.rehearsal.advance", wraps=rehearsal.advance) as advance:
            first = rehearsal.deliver(self.user, "acp:acp-one", "same", "say", "We help teams.", "pitch_60", lang="en")
            second = rehearsal.deliver(self.user, "acp:acp-one", "same", "say", "We help teams.", "pitch_60", lang="en")
            self.assertEqual(advance.call_count, 1)
        self.assertEqual(first, second)


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class AccountTests(TestCase):
    def link(self):
        return re.search(r"https?://\S+", mail.outbox[-1].body).group(0)

    def test_registration_verification_login_and_reset(self):
        client = Client()
        post(client, "init", {"zone": "UTC", "language_hint": "en"})
        response = post(client, "register", {
            "name": "Ada", "email": "Ada@Example.com", "password": "correct-horse-staple",
            "password2": "correct-horse-staple", "practice_language": "en",
        })
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(len(mail.outbox), 1)
        link = self.link()
        self.assertIn("/verify/", link)
        page = client.get(link)
        self.assertContains(page, "verified")
        user = User.objects.get(email="ada@example.com")
        self.assertTrue(user.profile.email_verified)
        second = client.get(link)
        self.assertContains(second, "used")
        client.post("/api/logout", data="{}", content_type="application/json")
        login = post(client, "login", {"email": "ADA@example.com", "password": "correct-horse-staple"})
        self.assertEqual(login.status_code, 200)
        forgot = post(client, "forgot", {"email": "ada@example.com"})
        self.assertEqual(forgot.status_code, 200)
        reset_link = self.link()
        self.assertIn("/reset/", reset_link)
        reset_page = client.get(reset_link)
        self.assertContains(reset_page, "reset")
        uid, token = reset_link.rstrip("/").split("/")[-2:]
        changed = post(client, "reset_password", {
            "uid": uid, "token": token, "password": "another-long-pass", "password2": "another-long-pass"
        })
        self.assertEqual(changed.status_code, 200, changed.content)
        reused = post(client, "reset_password", {
            "uid": uid, "token": token, "password": "another-long-pass", "password2": "another-long-pass"
        })
        self.assertEqual(reused.status_code, 400)

    def test_guest_progress_moves_into_account(self):
        client = Client()
        post(client, "init", {"zone": "UTC", "language_hint": "ru"}).json()
        item = content.scenario(content.LESSONS[0]["scenario"], "ru")
        result = post(client, "course", {"index": 0, "step": 0, "choice": item["concern_ok"], "key": "guest-step"})
        self.assertTrue(result.json()["ok"])
        response = post(client, "register", {
            "name": "Ada", "email": "guest@example.com", "password": "correct-horse-staple",
            "password2": "correct-horse-staple", "practice_language": "ru",
        })
        self.assertEqual(response.status_code, 200, response.content)
        data = response.json()
        self.assertEqual(data["progress"]["lessons"]["0"]["step"], 1)
        self.assertFalse(data["profile"]["guest"])
        self.assertEqual(data["profile"]["language"], "ru")

    def test_duplicate_email_is_case_insensitive_and_neutral_reset(self):
        make("Case@Example.com")
        client = Client()
        response = post(client, "register", {
            "name": "X", "email": "case@example.com", "password": "correct-horse-staple",
            "password2": "correct-horse-staple",
        })
        self.assertEqual(response.status_code, 400)
        mail.outbox.clear()
        neutral = post(client, "forgot", {"email": "unknown@example.com"})
        self.assertEqual(neutral.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(neutral.json()["mail_state"], "sent")

    def test_email_change_and_delete(self):
        user = make("old@example.com")
        client = Client()
        client.force_login(user)
        change = post(client, "change_email", {
            "password": "a-long-example-pass", "new_email": "new@example.com"
        })
        self.assertEqual(change.status_code, 200)
        link = self.link()
        client.get(link)
        user.refresh_from_db()
        self.assertEqual(user.email, "new@example.com")
        self.assertTrue(user.profile.email_verified)
        practice = Practice.objects.create(
            user=user, key="one", report={"counts": {}, "mode_key": "pitch", "language": "en"},
            mode_key="pitch", language="en", analysis={},
        )
        Transcript.objects.create(
            practice=practice, user=user, language="en", mode="pitch",
            expires=now() + timedelta(days=1),
        )
        deleted = post(client, "delete_account", {
            "password": "a-long-example-pass", "confirm": "DELETE"
        })
        self.assertEqual(deleted.status_code, 200, deleted.content)
        self.assertFalse(User.objects.filter(pk=user.pk).exists())
        self.assertFalse(Practice.objects.filter(pk=practice.pk).exists())
        self.assertFalse(Transcript.objects.filter(practice_id=practice.pk).exists())

    def test_token_statuses(self):
        user = make("status@example.com")
        user.profile.email_verified = False
        user.profile.save()
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = accounts.verify_token.make_token(user)
        self.assertEqual(accounts.token_status(user, token), "valid")
        self.assertEqual(accounts.token_status(user, token, timeout=-1), "expired")
        self.assertEqual(accounts.token_status(user, "bad-token"), "invalid")
        profile = user.profile
        profile.email_verified = True
        profile.save()
        self.assertEqual(accounts.token_status(user, token), "used")
        self.assertTrue(uid)

    def test_csrf_is_enforced(self):
        client = Client(enforce_csrf_checks=True)
        response = client.post("/api/init", data="{}", content_type="application/json")
        self.assertEqual(response.status_code, 403)


class TranscriptTests(TestCase):
    def setUp(self):
        self.user = make()
        self.client = Client()
        self.client.force_login(self.user)
        self.report = {
            "mode_key": "pitch",
            "seconds": 60,
            "goal": "pitch",
            "counts": {"words": 30, "voice": 1, "pauses": 1, "frames": 10, "face": 9},
            "segments": [
                {"role": "learner", "text": "For example, we can send the pilot plan.", "start_ms": 0, "end_ms": 4000},
                {"role": "learner", "text": "Um, I will send it on Friday.", "start_ms": 5000, "end_ms": 9000},
            ],
            "consent": {"transcript": True, "analysis": True, "cloud": False},
        }

    def test_save_edit_export_and_remove(self):
        response = post(self.client, "practice", {"key": "p1", "report": self.report})
        self.assertEqual(response.status_code, 200, response.content)
        data = response.json()
        practice = Practice.objects.get()
        self.assertEqual(practice.analysis["channels"]["text"], "available")
        self.assertTrue(practice.analysis["improvements"])
        transcript = data["reports"][0]["transcript"]
        self.assertEqual(len(transcript["segments"]), 2)
        segment = transcript["segments"][0]
        edited = post(self.client, "transcript_edit", {
            "segment": segment["id"], "text": "For example, we can send two pilot plans."
        })
        self.assertEqual(edited.status_code, 200, edited.content)
        self.assertEqual(Practice.objects.get().analysis["metrics"]["words"], 15)
        export = self.client.get(f"/transcript/{practice.pk}/txt")
        self.assertContains(export, "pilot plans")
        export_json = self.client.get(f"/transcript/{practice.pk}/json")
        self.assertContains(export_json, "segments")
        post(self.client, "remove", {"id": practice.pk})
        self.assertFalse(Practice.objects.exists())
        self.assertFalse(Transcript.objects.exists())
        post(self.client, "practice", {"key": "p1", "report": self.report})
        self.assertFalse(Practice.objects.exists())

    def test_transcript_consent_is_separate(self):
        self.report["consent"]["transcript"] = False
        response = post(self.client, "practice", {"key": "p2", "report": self.report})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        practice = Practice.objects.get()
        self.assertFalse(Transcript.objects.exists())
        self.assertEqual(data["reports"][0]["transcript"], None)
        self.assertTrue(all(not item["quote"] for item in practice.analysis["improvements"]))
        self.assertEqual(practice.analysis["channels"]["text"], "available")

    def test_text_only_report_does_not_invent_voice_or_video(self):
        report = {
            "mode_key": "qa",
            "seconds": 30,
            "segments": [{"role": "learner", "text": "What would make this a priority for you?", "start_ms": 0, "end_ms": 3000}],
            "counts": {},
            "consent": {"transcript": True, "analysis": True, "cloud": False},
            "text_input": True,
        }
        response = post(self.client, "practice", {"key": "p3", "report": report})
        analysis_data = response.json()["reports"][0]["analysis"]
        self.assertEqual(analysis_data["channels"]["voice"], "unavailable")
        self.assertEqual(analysis_data["channels"]["video"], "unavailable")
        self.assertEqual(analysis_data["channels"]["pulse"], "unavailable")
        self.assertTrue(analysis_data["limits"])

    def test_voice_only_report_does_not_invent_text(self):
        report = {"mode_key": "pitch", "seconds": 10, "counts": {"voice": 1, "pauses": 1}, "segments": [], "consent": {"transcript": True}}
        post(self.client, "practice", {"key": "p9", "report": report})
        analysis_data = Practice.objects.get().analysis
        self.assertEqual(analysis_data["summary_key"], "summary.voice_only")
        self.assertIsNone(analysis_data["metrics"]["words"])
        self.assertEqual(analysis_data["channels"]["text"], "unavailable")

    def test_camera_off_marks_video_unavailable(self):
        report = dict(self.report)
        report["counts"] = {"frames": 10, "face": 10, "cameraOff": 1}
        post(self.client, "practice", {"key": "p8", "report": report})
        analysis_data = Practice.objects.get().analysis
        self.assertEqual(analysis_data["channels"]["video"], "unavailable")
        self.assertNotIn("improve.framing", [item["title_key"] for item in analysis_data["improvements"]])

    def test_video_missing_face_is_not_a_personality_judgement(self):
        report = dict(self.report)
        report["counts"] = {"frames": 20, "face": 2, "voice": 1}
        post(self.client, "practice", {"key": "p4", "report": report})
        analysis_data = Practice.objects.get().analysis
        titles = [item["title_key"] for item in analysis_data["improvements"]]
        self.assertIn("improve.framing", titles)
        self.assertNotIn("confident", str(analysis_data).lower())
        self.assertNotIn("lied", str(analysis_data).lower())

    def test_advice_uses_real_phrase_and_interval(self):
        post(self.client, "practice", {"key": "p5", "report": self.report})
        analysis_data = Practice.objects.get().analysis
        filler = next(item for item in analysis_data["improvements"] if item["title_key"] == "improve.filler")
        self.assertIn("Um", filler["quote"])
        self.assertEqual(filler["start_ms"], 5000)
        self.assertEqual(filler["end_ms"], 9000)
        self.assertTrue(filler["exercise_key"])

    def test_transcript_expiry_and_cleanup(self):
        post(self.client, "practice", {"key": "p7", "report": self.report})
        practice = Practice.objects.get()
        transcript = practice.transcript
        transcript.expires = now() - timedelta(seconds=1)
        transcript.save()
        self.assertIsNone(transcripts.serialized(practice))
        transcripts.cleanup_expired()
        self.assertFalse(Transcript.objects.exists())
        practice.refresh_from_db()
        self.assertTrue(all(not item["quote"] for item in practice.analysis["improvements"]))
        self.assertFalse(practice.transcript_saved)

    def test_isolation_between_users(self):
        post(self.client, "practice", {"key": "p6", "report": self.report})
        practice = Practice.objects.get()
        other = make("stranger@example.com")
        stranger = Client()
        stranger.force_login(other)
        self.assertFalse(stranger.get(f"/transcript/{practice.pk}/txt").status_code == 200)
        post(stranger, "remove", {"id": practice.pk})
        self.assertTrue(Practice.objects.exists())
        state = post(stranger, "init", {"zone": "UTC"}).json()
        self.assertEqual(state["reports"], [])


class ReportValidationTests(TestCase):
    def setUp(self):
        self.user = make()
        self.client = Client()
        self.client.force_login(self.user)

    def test_rejects_bad_reports(self):
        for report in (
            {"mode_key": "private", "seconds": 10},
            {"mode_key": "pitch", "seconds": 0},
            {"mode_key": "pitch", "seconds": 10, "key": ""},
        ):
            key = report.pop("key", "k")
            response = post(self.client, "practice", {"key": key, "report": report})
            self.assertEqual(response.status_code, 400)
        self.assertEqual(Practice.objects.count(), 0)

    def test_language_switch_keeps_progress_and_translates_errors(self):
        item = content.scenario(content.LESSONS[0]["scenario"], "ru")
        post(self.client, "course", {"index": 0, "step": 0, "choice": item["concern_ok"], "key": "l1"})
        self.client.post(
            "/api/profile", data=json.dumps({"language": "ru"}), content_type="application/json",
            HTTP_X_LANG="ru"
        )
        state = post(self.client, "init", {"zone": "UTC"}).json()
        self.assertEqual(state["profile"]["language"], "ru")
        self.assertEqual(state["progress"]["lessons"]["0"]["step"], 1)
        response = post(self.client, "chat", {"command": "say", "text": "", "key": "empty"})
        self.assertEqual(response.status_code, 400)
        self.assertNotIn("practice.", response.json()["error"])


class BookingTests(TestCase):
    def setUp(self):
        self.student = make("student@example.com")
        self.coach_user = make("coach@example.com")
        self.other = make("other@example.com")
        self.coach = Coach.objects.create(user=self.coach_user, name="Coach", approved=True)
        self.slot = Slot.objects.create(coach=self.coach, start=now() + timedelta(minutes=4))

    def hold(self, user, **kwargs):
        meetings.update(user, {"action": "hold", "slot": self.slot.pk, "topic": "pitch", **kwargs})

    def test_competing_booking_and_ics(self):
        self.hold(self.student)
        with self.assertRaises(ValueError):
            self.hold(self.other)
        meeting = Meeting.objects.get()
        meetings.update(self.student, {"action": "confirm", "id": meeting.pk})
        self.assertEqual(meetings.signal(self.coach_user, {"id": meeting.pk}), {"messages": []})
        self.assertIn("BEGIN:VCALENDAR", meetings.ics(meeting))
        self.client_student = Client()
        self.client_student.force_login(self.student)
        response = self.client_student.get(f"/meeting/{meeting.pk}.ics")
        self.assertContains(response, "BEGIN:VCALENDAR")
        meetings.update(self.student, {"action": "cancel", "id": meeting.pk})
        self.assertEqual(Meeting.objects.get().state, "cancelled")

    def test_outcome_assignment_and_notifications(self):
        past = Slot.objects.create(coach=self.coach, start=now() - timedelta(minutes=5))
        meeting = Meeting.objects.create(
            student=self.student, slot=past, state="confirmed", expires=now(),
            topic="pitch", confirmations=[self.student.pk, self.coach_user.pk],
        )
        meetings.update(self.coach_user, {"action": "outcome", "id": meeting.pk, "outcome": "completed"})
        meeting.refresh_from_db()
        self.assertEqual(meeting.state, "completed")
        meetings.update(self.coach_user, {"action": "assign", "id": meeting.pk, "lesson": 0, "notes": "Next step"})
        self.assertTrue(Exercise.objects.filter(user=self.student, source="coach").exists())
        self.assertTrue(Notice.objects.filter(user=self.student, kind="meeting").exists())

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_reminders_are_idempotent(self):
        slot = Slot.objects.create(coach=self.coach, start=now() + timedelta(hours=1))
        Meeting.objects.create(student=self.student, slot=slot, state="confirmed", expires=now())
        call_command("send_reminders", verbosity=0, stdout=io.StringIO())
        first = Notice.objects.filter(kind__startswith="reminder24:").count()
        self.assertEqual(first, 2)
        call_command("send_reminders", verbosity=0, stdout=io.StringIO())
        self.assertEqual(Notice.objects.filter(kind__startswith="reminder24:").count(), first)

    def test_reschedule(self):
        self.hold(self.student)
        meeting = Meeting.objects.get()
        meetings.update(self.student, {"action": "confirm", "id": meeting.pk})
        second = Slot.objects.create(coach=self.coach, start=now() + timedelta(hours=1))
        self.hold(self.student, previous=meeting.pk, slot=second.pk)
        meeting.refresh_from_db()
        self.assertEqual(meeting.state, "confirmed")
        meetings.update(self.student, {"action": "confirm", "id": Meeting.objects.latest("pk").pk})
        meeting.refresh_from_db()
        self.assertEqual(meeting.state, "rescheduled")


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class AiAndMailTests(TestCase):
    def test_ai_usage_and_duplicate(self):
        user = make()
        payload = {"session": "a", "text": "Hello", "key": "1", "consent": True}
        with (
            patch.dict(
                "os.environ",
                {
                    "AI_API_KEY": "fake",
                    "AI_BASE_URL": "https://ai.test/v1",
                    "AI_MODEL": "test-model",
                    "AI_DAILY_CALLS": "2",
                    "AI_SESSION_CALLS": "1",
                },
            ),
            patch("buyerrehearsal.ai.httpx.post") as request,
        ):
            request.return_value.json.return_value = {
                "choices": [{"message": {"content": "How?"}}],
                "usage": {"completion_tokens": 12},
            }
            self.assertEqual(ai.reply(user, payload)["metrics"]["completion_tokens"], 12)
            self.assertEqual(request.call_args.args[0], "https://ai.test/v1/chat/completions")
            self.assertEqual(request.call_args.kwargs["json"]["model"], "test-model")
            self.assertEqual(request.call_args.kwargs["json"]["thinking"], {"type": "disabled"})
            with self.assertRaises(ValueError):
                ai.reply(user, payload)
            self.assertEqual(request.call_count, 1)
            self.assertEqual(Usage.objects.count(), 1)

    def test_mail_uses_profile_language(self):
        user = make("langmail@example.com")
        user.profile.language = "ru"
        user.profile.save()
        sent, _ = accounts.send_verification(user)
        self.assertTrue(sent)
        self.assertIn("Подтверди", mail.outbox[-1].subject)

    def test_mail_is_unconfigured_without_backend(self):
        user = make()
        with self.settings(EMAIL_BACKEND="django.core.mail.backends.dummy.EmailBackend"):
            self.assertFalse(accounts.mail_configured())
            sent, _ = accounts.send_verification(user)
            self.assertFalse(sent)


class StaticAndPageTests(TestCase):
    def test_pages_and_assets(self):
        client = Client()
        home = client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertContains(home, "/static/app.js")
        root = Path(__file__).resolve().parent
        self.assertTrue((root / "static" / "vendor" / "three.module.js").exists())
        self.assertTrue((root / "static" / "assistant.js").exists())
        self.assertIn("THREE", (root / "static" / "assistant.js").read_text(encoding="utf-8"))
        self.assertTrue((root / "static" / "locales" / "kk.json").exists())
        self.assertEqual(client.get("/health").status_code, 200)

    def test_health_and_api_language(self):
        client = Client()
        response = client.post(
            "/api/init", data=json.dumps({"zone": "UTC", "language_hint": "ru"}),
            content_type="application/json", HTTP_X_LANG="ru"
        )
        self.assertIn("Питч", response.json()["scenarios"][0]["title"])