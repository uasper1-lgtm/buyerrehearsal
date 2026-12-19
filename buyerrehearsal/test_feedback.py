from datetime import timedelta

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.utils.timezone import now

from . import analysis, transcripts
from .models import Practice, Profile, Transcript


def line(text, start=5000, end=9000, role="learner"):
    return {"role": role, "text": text, "start_ms": start, "end_ms": end}


def report(**changes):
    return {
        "mode_key": "negotiation", "focus": "presence", "seconds": 45,
        "scenario": "procurement_discount", "goal": "Scope",
        "counts": {"frames": 65, "face": 62, "hands": 4, "handMarks": [1000, 6650],
                   "voice": 1, "pauses": 2, "pauseMarks": [[0, 2100], [9100, 11200]]},
        "consent": {"transcript": True, "analysis": True},
        "segments": [line("For example, a guarantee?", 0, 2000, "buyer"),
                     line("Um, fast versus thorough.")],
        **changes,
    }


class FeedbackTests(SimpleTestCase):
    def test_feedback_distinguishes_the_speakers_and_the_sensor_events(self):
        sample = report()
        feedback = analysis.analyse_report(sample, sample["segments"])
        self.assertEqual(feedback["metrics"]["questions"], 0)
        self.assertEqual(feedback["metrics"]["examples"], 0)
        self.assertEqual(feedback["metrics"]["fillers"], 1)
        pause = feedback["strengths"][0]
        self.assertEqual((pause["start_ms"], pause["end_ms"]), (9100, 11200))
        self.assertFalse(pause["quote"])
        gesture = feedback["improvements"][0]
        self.assertEqual(gesture["start_ms"], 6650)
        self.assertEqual(gesture["exercise_key"], "exercise.contrast")
        self.assertIn("versus", gesture["quote"])
        self.assertNotIn("guarantee", str(feedback))

    def test_feedback_is_local_and_anchored_in_each_language(self):
        samples = {
            "en": "Um, for example, this year versus last year.",
            "ru": "Эм, например, раньше мы считали вручную, теперь автоматически.",
            "zh": "嗯，例如以前手工计算，现在自动计算。",
            "es": "Eh, por ejemplo, antes calculábamos a mano.",
            "kk": "Мм, мысалы, бұрын қолмен санайтынбыз, қазір автоматты түрде.",
        }
        for lang, sample in samples.items():
            with self.subTest(lang=lang):
                feedback = analysis.analyse_report(report(), [line(sample)], lang)
                self.assertEqual(feedback["metrics"]["examples"], 1)
                self.assertEqual(feedback["metrics"]["fillers"], 1)
                self.assertEqual(feedback["improvements"][0]["exercise_key"], "exercise.contrast")
                localized = analysis.localize_analysis(feedback, lang)
                for item in localized["improvements"]:
                    for key in ("title", "why", "exercise"):
                        self.assertNotEqual(item[key], item[key + "_key"])
                if lang == "zh":
                    self.assertIsNone(feedback["metrics"]["wpm"])

    def test_aggregate_signals_cannot_invent_a_specific_moment(self):
        sample = report(counts={"voice": 1, "pauses": 0, "wpm": 500, "frames": 50,
                                "face": 1, "hands": 0, "cameraOff": 1})
        result = analysis.analyse_report(sample, [line("We have options.")])
        self.assertEqual(result["channels"]["video"], "unavailable")
        self.assertNotIn("frames", result["metrics"])
        self.assertEqual(result["metrics"]["wpm"], 4)
        for item in result["improvements"]:
            self.assertNotEqual(item["source"], "video")
            if item["source"] == "voice":
                self.assertIsNone(item["start_ms"])
                self.assertIsNone(item["end_ms"])
        self.assertIn("improve.pause", [item["title_key"] for item in result["improvements"]])

    def test_text_import_has_no_measured_time_or_sensor_findings(self):
        feedback = analysis.analyse_report(report(text_input=True), [line("Um, " + "test " * 200)])
        self.assertIsNone(feedback["metrics"]["wpm"])
        self.assertTrue(feedback["improvements"])
        for item in feedback["improvements"]:
            self.assertIsNone(item["start_ms"])
            self.assertIsNone(item["end_ms"])
            self.assertEqual(item["source"], "text")

    def test_invalid_sensor_data_and_unmatched_speech(self):
        counts = {"handMarks": [False, 1000, 1000, "name", -3, 90000],
                  "pauseMarks": [None, [1], [99, 2], ["0", 4000], [100, 150], [0, 1800]]}
        self.assertEqual(analysis.valid_marks(counts, 30), {"handMarks": [1000], "pauseMarks": [[0, 1800]]})
        feedback = analysis.analyse_report(report(), [line("Important", 20000, 25000)])
        self.assertEqual(feedback["improvements"][0]["quote"], "")

    def test_different_goals_cannot_show_deltas(self):
        first = report(counts={"fillers": 9})
        other = report(counts={"fillers": 0}, goal="Salary")
        self.assertFalse(analysis.compare_reports(other, first)["comparable"])
        self.assertEqual(analysis.compare_reports(other, first)["deltas"], {})


class TranscriptLifecycleTests(TestCase):
    def setUp(self):
        user = User.objects.create_user("speaker")
        Profile.objects.create(user=user, practice_language="ru", language="es")
        self.client.force_login(user)

    def submit(self, key, **kwargs):
        response = self.client.post("/api/practice", {"key": key, "report": report(**kwargs)},
                                    content_type="application/json")
        self.assertEqual(response.status_code, 200)
        return Practice.objects.get(key=key)

    def test_edit_uses_original_language_and_refreshes_next_comparison(self):
        first = self.submit("first", segments=[line("Эм, мы можем всё.")])
        second = self.submit("second", segments=[line("Например, сравним эти предложения.")])
        self.assertEqual(second.analysis["compare"]["deltas"]["fillers"], -1)
        owner = first.user
        Profile.objects.filter(user=owner).update(practice_language="en")
        transcripts.edit_segment(owner, first.transcript.segments.get().pk,
                                 "Например, мы сможем сравнить два предложения.", "es")
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.analysis["metrics"]["examples"], 1)
        self.assertEqual(first.analysis["metrics"]["frames"], 65)
        self.assertEqual(second.analysis["compare"]["deltas"]["fillers"], 0)
        self.assertEqual(first.report["counts"]["handMarks"], [1000, 6650])

    def test_unauthorized_and_expired_text_never_reappears(self):
        private = line("Гарантия на 9238746 единиц.")
        no_text = self.submit("off", segments=[private], consent={"transcript": False})
        self.assertFalse(no_text.transcript_saved)
        self.assertNotIn("9238746", str(no_text.analysis))
        self.assertNotIn("9238746", str(no_text.report))
        old = self.submit("old", segments=[private])
        transcript = old.transcript
        transcript.expires = now() - timedelta(seconds=1)
        transcript.save()
        for fmt in ("txt", "json"):
            self.assertEqual(self.client.get(f"/transcript/{old.pk}/{fmt}").status_code, 404)
        self.assertFalse(transcripts.text_of(old))
        transcripts.cleanup_expired(old.user)
        old.refresh_from_db()
        self.assertNotIn("9238746", str(old.analysis))
        self.assertNotIn("9238746", str(old.report))
        self.assertFalse(Transcript.objects.exists())
