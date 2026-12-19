"""Coaches, availability, bookings, reminders and the two-person room."""

import base64
import hmac
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Q
from django.utils.timezone import is_naive, now

from . import accounts, i18n
from .models import Coach, Exercise, Meeting, Notice, Signal, Slot

DURATION = timedelta(minutes=30)
HOLD = timedelta(minutes=5)


def _lang(user):
    profile = getattr(user, "profile", None)
    return profile.language if profile and profile.language else "en"


def events(user):
    return Meeting.objects.filter(Q(student=user) | Q(slot__coach__user=user)).select_related(
        "slot__coach__user", "student"
    )


def clean():
    Meeting.objects.filter(state="held", expires__lte=now()).update(state="expired")
    Signal.objects.filter(expires__lte=now()).delete()


def calendar(user):
    clean()
    lang = _lang(user)
    profile = getattr(user, "profile", None)
    coaches = Coach.objects.filter(approved=True)
    mine = coaches.filter(user=user).first()
    booked = Meeting.objects.filter(state__in=["confirmed", "held"]).values("slot_id")
    slots = (
        Slot.objects.filter(coach__approved=True, active=True, start__gt=now())
        .exclude(pk__in=booked)
        .order_by("start")
    )
    meetings = []
    for meeting in events(user).exclude(state="expired").order_by("-id")[:40]:
        meetings.append(
            {
                "id": meeting.pk,
                "coach": meeting.slot.coach.name,
                "coach_id": meeting.slot.coach_id,
                "student": meeting.student.username,
                "hosting": meeting.student_id != user.id,
                "start": meeting.slot.start,
                "state": meeting.state,
                "topic": meeting.topic,
                "notes": meeting.notes,
                "lesson": meeting.lesson,
                "assignment_key": meeting.assignment_key,
                "outcome": meeting.outcome,
                "confirmed": user.id in meeting.confirmations,
                "confirmations": meeting.confirmations,
                "expires": meeting.expires,
                "ics": f"/meeting/{meeting.pk}.ics",
            }
        )
    return {
        "coach": mine.pk if mine else None,
        "coaches": list(coaches.values("id", "name", "bio", "languages")),
        "slots": list(slots.values("id", "coach_id", "start")[:300]),
        "meetings": meetings,
        "notices": list(
            Notice.objects.filter(user=user).order_by("-id").values(
                "id", "message", "kind", "link", "read", "created"
            )[:20]
        ),
        "zone": profile.zone if profile else "UTC",
        "language": lang,
        "now": now(),
    }


def check(cond):
    if not cond:
        raise ValueError("errors.unavailable")


def _notice(user, key, meeting, email=True):
    lang = _lang(user)
    message = i18n.t(lang, key, id=meeting.pk)
    accounts.notify(user, message, kind="meeting", link="#people", email_body=message if email else "")


def publish(user, d):
    coach = Coach.objects.select_for_update().get(user=user, approved=True)
    if d.get("remove"):
        slot = Slot.objects.get(pk=d["remove"], coach=coach)
        check(not slot.meeting_set.filter(state__in=["held", "confirmed"]).exists())
        slot.active = False
        slot.save()
        accounts.audit(user, "slot.removed", f"slot:{slot.pk}")
        return
    start = datetime.fromisoformat(d["start"])
    check(not is_naive(start) and now() < start < now() + timedelta(days=365))
    check(
        not Slot.objects.filter(
            coach=coach, active=True, start__gt=start - DURATION, start__lt=start + DURATION
        ).exists()
    )
    Slot.objects.update_or_create(coach=coach, start=start, defaults={"active": True})
    accounts.audit(user, "slot.published", f"coach:{coach.pk}")


@transaction.atomic
def update(user, d, request=None):
    clean()
    action = d.get("action")
    if action == "publish":
        return publish(user, d)
    if action == "hold":
        slot = (
            Slot.objects.select_for_update(of=("self",))
            .select_related("coach")
            .get(pk=d.get("slot"), coach__approved=True, active=True)
        )
        start = slot.start
        check(slot.coach.user_id != user.id and start > now())
        User.objects.select_for_update().get(pk=user.pk)
        previous = (
            events(user).get(pk=d.get("previous"), state="confirmed", student=user, slot__start__gt=now())
            if d.get("previous")
            else None
        )
        check(
            not Meeting.objects.filter(state__in=["held", "confirmed"])
            .filter(
                Q(slot=slot)
                | Q(student=user, slot__start__gt=start - DURATION, slot__start__lt=start + DURATION)
            )
            .exists()
        )
        meeting = Meeting.objects.create(
            student=user,
            slot=slot,
            previous=previous,
            topic=str(d.get("topic") or "")[:220],
            expires=now() + HOLD,
        )
        _notice(slot.coach.user, "notice.booked", meeting, email=False)
        accounts.audit(user, "meeting.held", f"meeting:{meeting.pk}")
        return
    meeting = events(user).select_for_update(of=("self",)).get(pk=d.get("id"))
    student = meeting.student_id == user.id
    coach = meeting.slot.coach
    check(coach.approved or action == "cancel")
    if action == "confirm":
        check(student and meeting.state == "held" and meeting.expires > now() and meeting.slot.start > now())
        if meeting.previous_id:
            old = Meeting.objects.select_for_update().get(
                pk=meeting.previous_id, student=user, state="confirmed", slot__start__gt=now()
            )
            old.state = "rescheduled"
            old.save()
            old.signal_set.all().delete()
            _notice(old.slot.coach.user, "notice.rescheduled", old)
            _notice(meeting.student, "notice.rescheduled", old)
        meeting.state = "confirmed"
        label = "notice.confirmed"
    elif action == "cancel":
        check(meeting.state in ["confirmed", "held"] and meeting.slot.start > now())
        meeting.state = "cancelled"
        label = "notice.cancelled"
    elif action == "attend":
        check(meeting.state in ["confirmed", "completed"] and now() >= meeting.slot.start)
        if user.id not in meeting.confirmations:
            meeting.confirmations = list(set(meeting.confirmations + [user.id]))
            if len(meeting.confirmations) >= 2:
                meeting.state = "completed"
            meeting.save()
            _notice(meeting.student if coach.user_id == user.id else coach.user, "notice.completed", meeting)
        return
    elif action == "outcome":
        check(not student and meeting.state in ["confirmed", "completed"] and now() > meeting.slot.start)
        outcome = d.get("outcome")
        check(outcome in ("completed", "no_show", "technical_failure"))
        meeting.outcome = outcome
        if outcome == "completed":
            meeting.state = "completed"
        elif outcome == "no_show":
            meeting.state = "no_show"
        else:
            meeting.state = "technical_failure"
        label = None
    elif action == "assign":
        check(not student and meeting.state == "completed" and d.get("lesson") in range(18))
        meeting.notes = str(d.get("notes") or "")[:800]
        meeting.lesson = d["lesson"]
        meeting.assignment_key = f"coach:{meeting.pk}"
        Exercise.objects.update_or_create(
            user=meeting.student,
            key=meeting.assignment_key,
            defaults={
                "title_key": f"lesson:{meeting.lesson}",
                "reason_key": "coach_assigned",
                "source": "coach",
                "done": False,
            },
        )
        _notice(meeting.student, "notice.assigned", meeting)
        label = None
    else:
        raise ValueError("errors.unavailable")
    meeting.save()
    if meeting.state != "confirmed":
        meeting.signal_set.all().delete()
    if label:
        _notice(meeting.student, label, meeting)
        _notice(coach.user, label, meeting)
    accounts.audit(user, f"meeting.{action}", f"meeting:{meeting.pk}")


def signal(user, d):
    meeting = events(user).get(pk=d.get("id"), state="confirmed", slot__coach__approved=True)
    start = meeting.slot.start
    check(start - timedelta(minutes=10) <= now() < start + DURATION + timedelta(minutes=10))
    if d.get("join"):
        servers = []
        if os.getenv("TURN_URL") and os.getenv("TURN_SECRET"):
            expires = int((start + DURATION + timedelta(minutes=10)).timestamp())
            username = f"{expires}:{meeting.pk}-{user.pk}"
            mac = hmac.digest(os.environ["TURN_SECRET"].encode(), username.encode(), "sha1")
            servers.append(
                {
                    "urls": os.environ["TURN_URL"],
                    "username": username,
                    "credential": base64.b64encode(mac).decode(),
                }
            )
        return {"iceServers": servers}
    if d.get("signal"):
        Signal.objects.create(
            meeting=meeting, sender=user, body=d["signal"], expires=now() + timedelta(minutes=2)
        )
    return {
        "messages": list(
            meeting.signal_set.filter(pk__gt=d.get("since", 0), expires__gt=now())
            .exclude(sender=user)
            .order_by("pk")
            .values("id", "body")
        )
    }


def for_user(user, pk):
    return events(user).get(pk=pk)


def ics(meeting):
    start = meeting.slot.start.astimezone(ZoneInfo("UTC"))
    end = start + DURATION
    def stamp(value):
        return value.strftime("%Y%m%dT%H%M%SZ")
    title = meeting.topic or "BuyerRehearsal"
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//BuyerRehearsal//EN",
        "BEGIN:VEVENT",
        f"UID:meeting-{meeting.pk}@buyerrehearsal.local",
        f"DTSTAMP:{stamp(now().astimezone(ZoneInfo('UTC')))}",
        f"DTSTART:{stamp(start)}",
        f"DTEND:{stamp(end)}",
        f"SUMMARY:{title}",
        f"DESCRIPTION:Coach {meeting.slot.coach.name} and learner {meeting.student.username}",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return "\r\n".join(lines)