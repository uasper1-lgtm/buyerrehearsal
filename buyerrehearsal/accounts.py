"""Account lifecycle helpers: tokens, email, throttling and audit."""

import re
import smtplib
import time
from datetime import datetime

from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator, default_token_generator
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.mail import EmailMultiAlternatives
from django.core.validators import validate_email
from django.db import transaction
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from . import i18n
from .models import Audit, Notice, Profile

TOKEN_TIMEOUT = 60 * 60 * 48
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class VerifyToken(PasswordResetTokenGenerator):
    def _make_hash_value(self, user, timestamp):
        profile = user.profile
        return (
            f"{user.pk}{timestamp}{user.email}{profile.email_verified}"
            f"{profile.pending_email}{profile.email_normalized}"
        )


verify_token = VerifyToken()


def normalize_email(value):
    return (value or "").strip().lower()


def valid_email(value):
    value = normalize_email(value)
    if not EMAIL_RE.match(value) or len(value) > 254:
        raise ValueError("account.email_invalid")
    try:
        validate_email(value)
    except ValidationError:
        raise ValueError("account.email_invalid") from None
    return value


def validate_password(password, user=None):
    from django.contrib.auth.password_validation import validate_password as django_validate

    if not isinstance(password, str) or len(password) < 10:
        raise ValueError("account.password_rules")
    try:
        django_validate(password, user)
    except ValidationError:
        raise ValueError("account.password_rules") from None
    return password


def email_available(email, exclude_user=None):
    qs = Profile.objects.filter(email_normalized=email)
    if exclude_user is not None:
        qs = qs.exclude(user=exclude_user)
    return not qs.exists()


def link_for(path, base_url=""):
    base = (getattr(settings, "PUBLIC_BASE_URL", "") or base_url or "http://127.0.0.1:8000").rstrip("/")
    return base + path


def mail_configured():
    backend = getattr(settings, "EMAIL_BACKEND", "")
    return not backend.endswith("dummy.EmailBackend")


def send_message(user, subject, body):
    if not mail_configured():
        return False
    recipient = user.profile.pending_email or user.email
    if not recipient:
        return False
    try:
        message = EmailMultiAlternatives(
            subject=subject,
            body=body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[recipient],
        )
        message.send(fail_silently=False)
        return True
    except (OSError, smtplib.SMTPException, ValueError, TypeError):  # SMTP failure must not change account state
        return False


def send_verification(user, base_url=""):
    profile = user.profile
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = verify_token.make_token(user)
    link = link_for(reverse("verify", args=[uid, token]), base_url)
    lang = profile.language or "en"
    sent = send_message(
        user,
        i18n.t(lang, "email.verify_subject"),
        i18n.t(lang, "email.verify_body", name=profile.display_name or user.username, link=link),
    )
    return sent, link


def send_reset(user, base_url=""):
    profile = user.profile
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    link = link_for(reverse("reset", args=[uid, token]), base_url)
    lang = profile.language or "en"
    sent = send_message(
        user,
        i18n.t(lang, "email.reset_subject"),
        i18n.t(lang, "email.reset_body", name=profile.display_name or user.username, link=link),
    )
    return sent, link


def notify(user, message, kind="", link="", email_body="", base_url=""):
    notice = Notice.objects.create(user=user, message=message[:250], kind=kind[:32], link=link[:120])
    if email_body:
        profile = user.profile
        lang = profile.language or "en"
        send_message(
            user,
            i18n.t(lang, "email.notice_subject", title=message[:80]),
            i18n.t(
                lang,
                "email.notice_body",
                name=profile.display_name or user.username,
                body=email_body,
                link=link_for(link or "/", base_url),
            ),
        )
    return notice


def throttle(key, limit=3, window=300):
    """Small cache-backed guard. Returns seconds to wait, or 0 when allowed."""
    bucket = f"throttle:{key}:{int(time.time() // window)}"
    try:
        count = cache.get_or_set(bucket, 0, timeout=window)
        if count >= limit:
            return window - int(time.time() % window)
        cache.set(bucket, count + 1, timeout=window)
        cache.add(f"throttle-seen:{key}", True, timeout=window)
        return 0
    except (ValueError, TypeError, OSError):
        return 0


def audit(actor, action, target="", **meta):
    Audit.objects.create(actor=actor if getattr(actor, "pk", None) else None, action=action[:64], target=str(target)[:64], meta=meta)


def _decode_timestamp(token):
    from django.utils.http import base36_to_int

    head, separator, digest = token.partition("-")
    if not separator or not re.fullmatch(r"[0-9a-z]{4,10}", head) or not re.fullmatch(r"[0-9a-f]{32}", digest):
        return None
    try:
        return base36_to_int(head)
    except ValueError:
        return None


def token_status(user, token, generator=verify_token, timeout=TOKEN_TIMEOUT):
    if not user or not token:
        return "invalid"
    stamp = _decode_timestamp(token)
    if stamp is None:
        return "invalid"
    age = (datetime.now() - datetime(2001, 1, 1)).total_seconds() - stamp
    if age > timeout:
        return "expired"
    if generator.check_token(user, token):
        return "valid"
    if generator is verify_token and user.profile.email_verified:
        return "used"
    return "invalid"


def check_identity(user, password):
    if not user or not user.check_password(password):
        raise ValueError("account.credentials")


def delete_user(user):
    with transaction.atomic():
        profile = Profile.objects.select_related("user").get(pk=user.profile.pk)
        Audit.objects.create(
            actor=None,
            action="account.deleted",
            target=f"user:{user.pk}",
            meta={"guest": profile.guest, "created": str(profile.user.date_joined.date())},
        )
        user.delete()

