from django.contrib.auth.models import User
from django.db import models


class Profile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    progress = models.JSONField(default=dict, blank=True)
    zone = models.CharField(max_length=64, default="UTC")
    goal = models.CharField(max_length=100, blank=True)
    guest = models.BooleanField(default=False)
    language = models.CharField(max_length=5, default="en")
    practice_language = models.CharField(max_length=5, default="en")
    display_name = models.CharField(max_length=80, blank=True)
    email_normalized = models.CharField(max_length=254, null=True, blank=True, unique=True)
    email_verified = models.BooleanField(default=False)
    pending_email = models.CharField(max_length=254, blank=True)
    focus = models.CharField(max_length=40, blank=True)
    motion = models.CharField(max_length=10, default="full")
    sound = models.BooleanField(default=True)
    consent_transcript = models.BooleanField(default=False)
    consent_cloud = models.BooleanField(default=False)


class Rehearsal(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    chat = models.CharField(max_length=150)
    data = models.JSONField(default=dict)
    expires = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "chat"], name="user_chat")]


class Receipt(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    chat = models.CharField(max_length=150)
    key = models.CharField(max_length=96)
    expires = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "chat", "key"], name="unique_delivery")]


class Coach(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    name = models.CharField(max_length=80)
    bio = models.CharField(max_length=450)
    languages = models.CharField(max_length=80, default="English")
    approved = models.BooleanField(default=False)

    def __str__(self):
        return self.name


class Slot(models.Model):
    coach = models.ForeignKey(Coach, on_delete=models.CASCADE)
    start = models.DateTimeField()
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["coach", "start"], name="unique_slot")]


class Meeting(models.Model):
    slot = models.ForeignKey(Slot, on_delete=models.CASCADE)
    student = models.ForeignKey(User, on_delete=models.CASCADE)
    state = models.CharField(max_length=30, default="held")
    expires = models.DateTimeField()
    topic = models.CharField(max_length=220, blank=True)
    previous = models.ForeignKey("self", null=True, on_delete=models.SET_NULL)
    notes = models.CharField(max_length=800, blank=True)
    lesson = models.IntegerField(null=True)
    confirmations = models.JSONField(default=list)
    outcome = models.CharField(max_length=30, blank=True)
    assignment_key = models.CharField(max_length=64, blank=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["slot"], condition=models.Q(state__in=["confirmed", "held"]), name="one_booking"
            )
        ]


class Signal(models.Model):
    meeting = models.ForeignKey(Meeting, on_delete=models.CASCADE)
    sender = models.ForeignKey(User, on_delete=models.CASCADE)
    body = models.JSONField()
    expires = models.DateTimeField()


class Notice(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    message = models.CharField(max_length=250)
    kind = models.CharField(max_length=32, blank=True)
    link = models.CharField(max_length=120, blank=True)
    read = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)


class Usage(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    session = models.CharField(max_length=64)
    key = models.CharField(max_length=96)
    created = models.DateTimeField(auto_now_add=True)
    metrics = models.JSONField(default=dict)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "key"], name="unique_usage")]


class Practice(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    key = models.CharField(max_length=96)
    created = models.DateTimeField(auto_now_add=True)
    report = models.JSONField()
    mode_key = models.CharField(max_length=32, default="pitch")
    language = models.CharField(max_length=5, default="en")
    goal = models.CharField(max_length=200, blank=True)
    analysis = models.JSONField(default=dict, blank=True)
    transcript_saved = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "key"], name="unique_practice")]


class Transcript(models.Model):
    practice = models.OneToOneField(Practice, on_delete=models.CASCADE, related_name="transcript")
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    language = models.CharField(max_length=5, default="en")
    mode = models.CharField(max_length=32, default="pitch")
    created = models.DateTimeField(auto_now_add=True)
    expires = models.DateTimeField()

    class Meta:
        indexes = [models.Index(fields=["user", "expires"])]


class Segment(models.Model):
    transcript = models.ForeignKey(Transcript, on_delete=models.CASCADE, related_name="segments")
    order = models.PositiveIntegerField(default=0)
    role = models.CharField(max_length=16, default="learner")
    text = models.TextField()
    start_ms = models.PositiveIntegerField(null=True, blank=True)
    end_ms = models.PositiveIntegerField(null=True, blank=True)
    precision = models.CharField(max_length=16, default="segment")
    edited_by = models.CharField(max_length=16, blank=True)
    edited_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["order", "pk"]


class Exercise(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    key = models.CharField(max_length=64)
    title_key = models.CharField(max_length=96)
    reason_key = models.CharField(max_length=96)
    source = models.CharField(max_length=24, default="system")
    due = models.DateField(null=True, blank=True)
    done = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "key"], name="unique_exercise")]


class Audit(models.Model):
    actor = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=64)
    target = models.CharField(max_length=64, blank=True)
    meta = models.JSONField(default=dict, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]

