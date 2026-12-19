"""Create one 24-hour and one 15-minute reminder per confirmed meeting.

Run from a scheduler (cron, Task Scheduler, systemd timer) every five minutes.
The command is idempotent: Notice.kind stores the reminder key so a repeated
run does not duplicate a message. External mail delivery is reported as
requested, never as guaranteed.
"""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils.timezone import now

from buyerrehearsal import accounts, i18n
from buyerrehearsal.models import Meeting, Notice


class Command(BaseCommand):
    help = "Queue reminders for confirmed meetings (24h and 15m windows)."

    def handle(self, *args, **options):
        sent = 0
        for meeting in Meeting.objects.filter(
            state="confirmed",
            slot__start__gt=now(),
            slot__start__lte=now() + timedelta(hours=24),
        ).select_related("slot__coach__user", "student"):
            remaining = meeting.slot.start - now()
            for label, window in (("reminder24", timedelta(hours=24)), ("reminder15", timedelta(minutes=15))):
                if remaining > window:
                    continue
                kind = f"{label}:{meeting.pk}"
                for user in (meeting.student, meeting.slot.coach.user):
                    if Notice.objects.filter(user=user, kind=kind).exists():
                        continue
                    lang = user.profile.language or "en"
                    message = i18n.t(lang, "notice.reminder", id=meeting.pk)
                    accounts.notify(
                        user,
                        message,
                        kind=kind,
                        link="#people",
                        email_body=message,
                    )
                    sent += 1
        self.stdout.write(self.style.SUCCESS(f"Reminder notices created: {sent}"))