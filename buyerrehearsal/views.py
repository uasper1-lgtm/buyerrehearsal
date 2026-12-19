import json
import secrets
from datetime import timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import IntegrityError, transaction
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from django.utils.timezone import now
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from . import accounts, ai, analysis, content, i18n, lessons, meetings, rehearsal, transcripts
from .models import Exercise, Notice, Practice, Profile, Receipt, Rehearsal, Signal

LANGUAGES = set(i18n.LANGUAGES)
MODES = {"pitch", "presentation", "qa", "live", "discovery", "negotiation"}
FOCUS = {"structure", "negotiation", "delivery", "presence"}


def ui_lang(request, profile=None):
    header = i18n.normalize(request.headers.get("X-Lang")) if request.headers.get("X-Lang") else None
    if header:
        return header
    if profile and profile.language in LANGUAGES:
        return profile.language
    return i18n.DEFAULT


def profile_for(user):
    profile, _ = Profile.objects.get_or_create(user=user)
    return profile


def state(user, lang=None):
    profile = profile_for(user)
    transcripts.cleanup_expired(user)
    lang = lang or (profile.language if profile.language in LANGUAGES else i18n.DEFAULT)
    chat = (
        Rehearsal.objects.filter(user=user, chat="web", expires__gt=now())
        .values_list("data", flat=True)
        .first()
    )
    reports = []
    for practice in Practice.objects.filter(user=user).order_by("-id")[:20]:
        stored_analysis = practice.analysis or analysis.analyse_report(
            practice.report or {}, (practice.report or {}).get("segments", []), practice.language or lang
        )
        reports.append(
            {
                "id": practice.pk,
                "created": practice.created,
                "mode_key": practice.mode_key,
                "scenario": (practice.report or {}).get("scenario", ""),
                "language": practice.language,
                "goal": practice.goal,
                "analysis": analysis.localize_analysis(stored_analysis, lang),
                "transcript": transcripts.serialized(practice, lang),
            }
        )
    coach = getattr(profile.user, "coach", None)
    return {
        "profile": {
            "name": profile.display_name or ("" if profile.guest else user.username),
            "display_name": profile.display_name,
            "email": user.email,
            "email_verified": profile.email_verified,
            "guest": profile.guest,
            "goal": profile.goal,
            "focus": profile.focus,
            "language": lang,
            "practice_language": profile.practice_language,
            "motion": profile.motion,
            "sound": profile.sound,
            "consent_transcript": profile.consent_transcript,
            "consent_cloud": profile.consent_cloud,
            "zone": profile.zone,
            "coach": coach.pk if coach else None,
            "member_since": user.date_joined,
        },
        "name": profile.display_name or ("" if profile.guest else user.username),
        "goal": profile.goal,
        "progress": profile.progress,
        "modules": [{"name": i18n.t(lang, f"module.{index}")} for index in range(6)],
        "lessons": content.all_lesson_meta(lang),
        "scenarios": [
            content.scenario_meta(item, lang) | {"title": content.scenario(item, lang)["title"]}
            for item in content.SCENARIO_IDS
        ],
        "chat": rehearsal.public_chat(chat or {}, lang),
        "speakers": {
            item["id"]: {k: item[k] for k in (
                "buyer", "opening", "questions", "probe", "objection", "pushback", "goal"
            )}
            for item in content.scenario_list(profile.practice_language)
        },
        "closing": content.engine(profile.practice_language)["closing"],
        "reports": reports,
        "notices": list(
            Notice.objects.filter(user=user).order_by("-id").values("id", "message", "kind", "link", "read", "created")[:20]
        ),
        "exercises": list(
            Exercise.objects.filter(user=user).order_by("done", "due", "-id").values(
                "id", "key", "title_key", "reason_key", "source", "due", "done", "created"
            )[:20]
        ),
        "ai": ai.enabled() and not profile.guest,
        "mail": accounts.mail_configured(),
        "languages": i18n.language_choices(),
        "features": {"speech_client": True, "transcript_ttl_days": settings.TRANSCRIPT_TTL_DAYS},
        "mode_keys": sorted(MODES),
        "content_version": content.CONTENT_VERSION,
    }


def _decode_user(uid):
    try:
        return User.objects.get(pk=force_str(urlsafe_base64_decode(uid)))
    except (User.DoesNotExist, ValueError, TypeError, OverflowError):
        return None


def _apply_verification(user):
    profile = profile_for(user)
    if profile.pending_email:
        user.email = profile.pending_email
        user.username = profile.pending_email[:150]
        profile.email_normalized = profile.pending_email
        profile.pending_email = ""
    profile.email_verified = True
    user.save()
    profile.save()
    accounts.audit(user, "email.verified", f"user:{user.pk}")


def _account_context(request, mode, uid, token, lang):
    user = _decode_user(uid)
    generator = accounts.verify_token if mode == "verify" else default_token_generator
    status = accounts.token_status(user, token, generator)
    if mode == "verify" and status == "valid":
        _apply_verification(user)
        status = "verified"
    if mode == "reset" and status == "valid":
        status = "reset"
    messages = {
        "verified": "account.verify_ok",
        "valid": "account.reset",
        "expired": "account.tokens_expired",
        "used": "account.tokens_used",
        "invalid": "account.tokens_invalid",
        "reset": "account.reset",
    }
    return {
        "mode": mode,
        "status": status,
        "uid": uid if status in ("valid", "reset") else "",
        "token": token if status in ("valid", "reset") else "",
        "message": i18n.t(lang, messages.get(status, "account.tokens_invalid")),
        "lang": lang,
        "title": i18n.t(lang, "account.verify" if mode == "verify" else "account.reset"),
        "labels": {
            "password": i18n.t(lang, "account.new_password"),
            "password2": i18n.t(lang, "account.password2"),
            "submit": i18n.t(lang, "account.reset"),
            "home": i18n.t(lang, "common.back"),
            "rules": i18n.t(lang, "account.password_rules"),
            "mismatch": i18n.t(lang, "account.password_mismatch"),
        },
        "ok": status in ("verified",),
    }


@ensure_csrf_cookie
def home(request):
    profile = profile_for(request.user) if request.user.is_authenticated else None
    lang = ui_lang(request, profile)
    return render(
        request,
        "index.html",
        {
            "lang": lang,
            "app_name": i18n.t(lang, "app.name"),
            "tagline": i18n.t(lang, "app.tagline"),
            "initial": {"language": lang, "mail": accounts.mail_configured()},
        },
    )


@never_cache
@ensure_csrf_cookie
def account_page(request, mode, uid, token):
    lang = ui_lang(request, profile_for(request.user) if request.user.is_authenticated else None)
    if mode not in ("verify", "reset"):
        raise Http404
    context = _account_context(request, mode, uid, token, lang)
    context["app_name"] = i18n.t(lang, "app.name")
    context["account"] = {
        "mode": context["mode"],
        "status": context["status"],
        "uid": context["uid"],
        "token": context["token"],
        "lang": context["lang"],
        "labels": context["labels"],
    }
    response = render(request, "account.html", context)
    response["Referrer-Policy"] = "same-origin"
    response["Cache-Control"] = "no-store"
    return response


def accounts_endpoint(request, op, d, lang):
    profile = profile_for(request.user) if request.user.is_authenticated else None
    if op == "logout":
        logout(request)
        return {}
    if op == "register":
        if request.user.is_authenticated and profile and not profile.guest:
            raise ValueError("errors.unavailable")
        email = accounts.valid_email(d.get("email"))
        name = str(d.get("name") or "").strip()[:80]
        password = d.get("password") or ""
        if password != d.get("password2"):
            raise ValueError("account.password_mismatch")
        if not name:
            name = email.split("@")[0][:80]
        accounts.validate_password(password, request.user if request.user.is_authenticated else None)
        with transaction.atomic():
            if request.user.is_authenticated and profile and profile.guest:
                user = User.objects.select_for_update().get(pk=request.user.pk)
                if not accounts.email_available(email, exclude_user=user):
                    raise ValueError("account.email_taken")
                user.username = email[:150]
                user.email = email
                user.set_password(password)
                user.save()
                profile = profile_for(user)
            else:
                if not accounts.email_available(email) or User.objects.filter(username=email[:150]).exists():
                    raise ValueError("account.email_taken")
                user = User(username=email[:150], email=email)
                user.set_password(password)
                user.full_clean()
                user.save()
                profile = Profile.objects.create(user=user)
            was_guest = bool(profile.guest)
            profile.guest = False
            profile.display_name = name
            profile.email_normalized = email
            profile.email_verified = False
            if d.get("language") in LANGUAGES:
                profile.language = d["language"]
            elif not was_guest and lang in LANGUAGES:
                profile.language = lang
            if d.get("practice_language") in LANGUAGES:
                profile.practice_language = d["practice_language"]
            profile.save()
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            accounts.audit(user, "account.registered", f"user:{user.pk}")
        sent, _ = accounts.send_verification(user, request.build_absolute_uri("/").rstrip("/"))
        return state(user, profile.language) | {"mail_state": "sent" if sent else "unconfigured"}
    if op == "login":
        identifier = str(d.get("email") or d.get("name") or "").strip()
        ip = request.META.get("REMOTE_ADDR", "local")
        wait = accounts.throttle("login:" + identifier.lower()[:120], limit=12, window=300)
        wait = wait or accounts.throttle("login-ip:" + ip, limit=30, window=300)
        if wait:
            raise ValueError("errors.rate")
        user = None
        if "@" in identifier:
            user = User.objects.filter(profile__email_normalized=identifier.lower()).first()
            user = user or User.objects.filter(email__iexact=identifier, is_active=True).first()
        if user is None:
            user = User.objects.filter(username=identifier, is_active=True).first()
        authed = authenticate(
            request,
            username=user.username if user else identifier,
            password=d.get("password") or "",
        )
        if authed is None or not authed.is_active:
            raise ValueError("account.credentials")
        login(request, authed, backend="django.contrib.auth.backends.ModelBackend")
        profile = profile_for(authed)
        if d.get("language") in LANGUAGES:
            profile.language = d["language"]
        profile.save()
        return state(authed, lang)
    if op == "forgot":
        email = accounts.valid_email(d.get("email"))
        ip = request.META.get("REMOTE_ADDR", "local")
        wait = accounts.throttle("forgot:" + email, limit=3, window=600)
        wait = wait or accounts.throttle("forgot-ip:" + ip, limit=10, window=600)
        if wait:
            raise ValueError("errors.rate")
        user = User.objects.filter(profile__email_normalized=email, is_active=True).first()
        sent = False
        if user:
            sent, _ = accounts.send_reset(user, request.build_absolute_uri("/").rstrip("/"))
        return {
            "ok": True,
            "message": i18n.t(lang, "account.reset_sent"),
            "mail_state": ("sent" if sent else "failed") if user else ("sent" if accounts.mail_configured() else "unconfigured"),
        }
    if not request.user.is_authenticated:
        raise ValueError("errors.auth")
    user = request.user
    profile = profile_for(user)
    if op == "resend":
        wait = accounts.throttle("resend:" + str(user.pk), limit=3, window=300)
        if wait:
            return {"ok": False, "wait": wait, "message": i18n.t(lang, "account.resend_wait", n=wait)}
        if profile.email_verified:
            return {"ok": True, "message": i18n.t(lang, "account.verified")}
        sent, _ = accounts.send_verification(user, request.build_absolute_uri("/").rstrip("/"))
        return {"ok": sent, "mail_state": "sent" if sent else "unconfigured",
                "message": i18n.t(lang, "account.verify_sent" if sent else "account.mail_unconfigured")}
    if op == "change_email":
        accounts.check_identity(user, d.get("password") or "")
        email = accounts.valid_email(d.get("new_email"))
        if not accounts.email_available(email, exclude_user=user) or User.objects.filter(
            username=email[:150]
        ).exclude(pk=user.pk).exists():
            raise ValueError("account.email_taken")
        profile.pending_email = email
        profile.save(update_fields=["pending_email"])
        sent, _ = accounts.send_verification(user, request.build_absolute_uri("/").rstrip("/"))
        return {"ok": sent, "mail_state": "sent" if sent else "unconfigured",
                "message": i18n.t(lang, "account.verify_sent" if sent else "account.mail_unconfigured")}
    if op == "reset_password":
        target = _decode_user(d.get("uid"))
        status = accounts.token_status(target, d.get("token"), default_token_generator)
        if status != "valid" or not target:
            raise ValueError("account.tokens_" + ("expired" if status == "expired" else "invalid"))
        password = d.get("password") or ""
        if password != d.get("password2"):
            raise ValueError("account.password_mismatch")
        accounts.validate_password(password, target)
        target.set_password(password)
        target.save()
        if request.user.is_authenticated and request.user.pk == target.pk:
            update_session_auth_hash(request, target)
        accounts.audit(target, "password.reset", f"user:{target.pk}")
        return {"ok": True, "message": i18n.t(lang, "account.reset_ok")}
    if op == "profile":
        if d.get("display_name") is not None:
            profile.display_name = str(d["display_name"]).strip()[:80]
        if d.get("goal") is not None:
            profile.goal = str(d["goal"]).strip()[:100]
        for key in ("language", "practice_language"):
            value = d.get(key)
            if value in LANGUAGES:
                setattr(profile, key, value)
        if d.get("focus") in FOCUS | {""}:
            profile.focus = d["focus"]
        if d.get("motion") in ("full", "reduced"):
            profile.motion = d["motion"]
        if isinstance(d.get("sound"), bool):
            profile.sound = d["sound"]
        for key in ("consent_transcript", "consent_cloud"):
            if isinstance(d.get(key), bool):
                setattr(profile, key, d[key])
        profile.save()
        return {"saved": True, "state": state(user, profile.language)}
    if op == "delete_account":
        accounts.check_identity(user, d.get("password") or "")
        if d.get("confirm") != "DELETE":
            raise ValueError("account.delete_type")
        accounts.delete_user(user)
        logout(request)
        return {"deleted": True}
    raise ValueError("errors.unavailable")


def _safe_report(d, lang):
    report = d.get("report") or {}
    mode_key = report.get("mode_key") or "pitch"
    if mode_key not in MODES:
        raise ValueError("practice.mode_invalid")
    try:
        seconds = int(report.get("seconds"))
    except (TypeError, ValueError):
        raise ValueError("practice.duration_invalid") from None
    if seconds <= 0 or seconds > (3600 if mode_key == "live" else 600):
        raise ValueError("practice.duration_invalid")
    counts = {}
    for field in (
        "words", "pauses", "face", "frames", "hands", "brows", "motion", "body", "pitch",
        "volume", "brightness", "wpm", "fillers", "examples", "actions", "questions",
        "pauseTime", "handTime", "faceTime", "voice", "cameraOff",
    ):
        value = (report.get("counts") or {}).get(field)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 100000:
            counts[field] = round(value, 2)
    segments = transcripts.normalize_segments(report.get("segments") or [])
    consent = report.get("consent") if isinstance(report.get("consent"), dict) else {}
    consent = {key: consent.get(key) is True for key in ("analysis", "transcript", "cloud")}
    if consent["analysis"]:
        counts.update(analysis.valid_marks(report.get("counts") or {}, seconds))
    pulse = report.get("pulse") if isinstance(report.get("pulse"), dict) else {}
    if pulse:
        try:
            bpm = float(pulse.get("bpm") or 0)
            coverage = float(pulse.get("coverage") or 0)
        except (TypeError, ValueError):
            pulse = {}
        else:
            pulse = {"bpm": round(bpm, 1), "coverage": round(coverage, 3)} if 20 <= bpm <= 240 and 0 <= coverage <= 1 else {}
    safe = {
        "mode_key": mode_key,
        "seconds": seconds,
        "counts": counts,
        "segments": segments if consent.get("transcript") else [],
        "consent": consent,
        "language": lang,
        "focus": str(report.get("focus") or "")[:40],
        "goal": str(report.get("goal") or "")[:200],
        "scenario": str(report.get("scenario") or "")[:64],
        "text_input": bool(report.get("text_input")),
    }
    if pulse:
        safe["pulse"] = pulse
    return safe


def save_practice(request, d, lang):
    user = request.user
    key = str(d.get("key") or "").strip()
    if not key or len(key) > 96:
        raise ValueError("practice.no_event")
    practice_lang = user.profile.practice_language or lang
    report = _safe_report(d, practice_lang)
    with transaction.atomic():
        Profile.objects.select_for_update().get(user=user)
        if Receipt.objects.filter(user=user, chat="removed-practice", key=key, expires__gt=now()).exists():
            return state(user, lang)
        if Practice.objects.filter(user=user, key=key).exists():
            return state(user, lang)
        previous = Practice.objects.filter(user=user).order_by("-id").first()
        raw_segments = transcripts.normalize_segments((d.get("report") or {}).get("segments") or [])
        analysis_data = analysis.analyse_report(report, raw_segments, practice_lang, previous)
        if not report["consent"].get("transcript"):
            analysis_data["strengths"] = [{**item, "quote": ""} for item in analysis_data["strengths"]]
            analysis_data["improvements"] = [{**item, "quote": ""} for item in analysis_data["improvements"]]
        practice = Practice.objects.create(
            user=user,
            key=key,
            report=report,
            mode_key=report["mode_key"],
            language=practice_lang,
            goal=str(d.get("report", {}).get("goal") or "")[:200],
            analysis=analysis_data,
        )
        if report["consent"].get("transcript") and raw_segments:
            transcripts.save(practice, user, raw_segments, practice_lang, report["mode_key"])
        Receipt.objects.create(user=user, chat="practice", key=key, expires=now() + timedelta(days=1))
        accounts.audit(user, "practice.saved", f"practice:{practice.pk}", mode=report["mode_key"])
    return state(user, lang)


def dispatch(request, op, d, lang):
    user = request.user
    profile = profile_for(user) if user.is_authenticated else None
    if op == "init":
        if not user.is_authenticated:
            with transaction.atomic():
                user = User.objects.create_user("guest_" + secrets.token_hex(10))
                profile = Profile.objects.create(
                    user=user,
                    guest=True,
                    language=d.get("language_hint") if d.get("language_hint") in LANGUAGES else "en",
                    practice_language=d.get("practice_language_hint") if d.get("practice_language_hint") in LANGUAGES else "en",
                    zone="UTC",
                )
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        profile = profile_for(user)
        zone = d.get("zone")
        if zone:
            ZoneInfo(zone)
            profile.zone = zone
        if profile.guest and d.get("language_hint") in LANGUAGES:
            profile.language = d["language_hint"]
        if profile.guest and d.get("practice_language_hint") in LANGUAGES:
            profile.practice_language = d["practice_language_hint"]
        profile.save()
        Rehearsal.objects.filter(expires__lte=now()).delete()
        Receipt.objects.filter(expires__lte=now()).delete()
        Signal.objects.filter(expires__lte=now()).delete()
        return state(user, profile.language)
    if op in ("logout", "register", "login", "forgot", "resend", "change_email", "reset_password", "profile", "delete_account"):
        if op in ("register", "login", "forgot") or request.user.is_authenticated:
            return accounts_endpoint(request, op, d, lang)
        raise ValueError("errors.auth")
    if not user.is_authenticated:
        raise ValueError("errors.auth")
    profile = profile_for(user)
    if op == "state":
        return state(user, lang)
    if op == "lesson":
        index = int(d.get("index", 0))
        data = lessons.lesson(index, lang)
        data["progress"] = profile.progress.get("lessons", {}).get(str(index), {})
        return data
    if op == "course":
        index = int(d.get("index", 0))
        step = int(d.get("step", 0))
        result = lessons.submit(user, index, step, d, d.get("key"), lang, d.get("elapsed"))
        return result
    if op == "scenario":
        item = content.scenario(d.get("id"), lang)
        return {"scenario": content.scenario_meta(item["id"], lang) | {"opening": item["opening"]}}
    if op == "scenarios":
        return {"scenarios": [content.scenario_meta(item, lang) for item in content.SCENARIO_IDS]}
    if op == "chat":
        command = d.get("command")
        if command not in ("start", "say", "coach", "retry", "finish", "reset"):
            raise ValueError("practice.command_unavailable")
        if command == "start" and d.get("brief") is not None and not isinstance(d.get("brief"), dict):
            raise ValueError("practice.brief_invalid")
        chat = rehearsal.deliver(
            user,
            "web",
            d.get("key"),
            command,
            d.get("text", ""),
            d.get("scenario") or d.get("kind") or "pitch_60",
            d.get("brief"),
            profile.practice_language or lang,
        )
        return {"chat": rehearsal.public_chat(chat, lang)}
    if op == "practice":
        return save_practice(request, d, lang)
    if op == "remove":
        with transaction.atomic():
            Profile.objects.select_for_update().get(user=user)
            practice = Practice.objects.filter(pk=d.get("id"), user=user).first()
            if practice:
                Receipt.objects.update_or_create(
                    user=user,
                    chat="removed-practice",
                    key=practice.key,
                    defaults={"expires": now() + timedelta(days=1)},
                )
                practice.delete()
                accounts.audit(user, "practice.deleted", f"practice:{practice.pk}")
        return state(user, lang)
    if op == "transcript_edit":
        practice = transcripts.edit_segment(user, int(d.get("segment")), d.get("text"), lang)
        return state(user, lang) | {"edited_practice": practice.pk}
    if op == "exercise_done":
        exercise = Exercise.objects.filter(user=user, key=d.get("key")).first()
        if exercise:
            exercise.done = True
            exercise.save(update_fields=["done"])
        return state(user, lang)
    if op == "notices_read":
        Notice.objects.filter(user=user).update(read=True)
        return state(user, lang)
    if op == "calendar":
        return meetings.calendar(user)
    if op == "booking":
        meetings.update(user, d, request)
        return meetings.calendar(user)
    if op == "signal":
        return meetings.signal(user, d)
    if op == "voice":
        return ai.reply(user, d)
    raise ValueError("errors.unavailable")


def _error(exc, lang):
    message = str(exc)
    catalog = i18n.catalog(lang)
    if message in catalog:
        return i18n.t(lang, message)
    if message.startswith(("account.", "practice.", "errors.", "lesson.", "scenario.")):
        return i18n.t(lang, message)
    if message and len(message) < 300:
        return message
    return i18n.t(lang, "common.error")


@require_POST
def api(request, op):
    lang = ui_lang(request, None)
    try:
        data = json.loads(request.body or b"{}")
        if not isinstance(data, dict):
            raise TypeError("common.error")
        if request.user.is_authenticated:
            lang = ui_lang(request, profile_for(request.user))
        result = dispatch(request, op, data, lang)
        return JsonResponse(result)
    except (
        ZoneInfoNotFoundError,
        IntegrityError,
        ValidationError,
        ObjectDoesNotExist,
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
        OverflowError,
        json.JSONDecodeError,
    ):
        return JsonResponse({"error": i18n.t(lang, "common.error")}, status=400)
    except ValueError as exc:
        return JsonResponse({"error": _error(exc, lang)}, status=400)


@require_GET
def transcript_download(request, pk, fmt):
    if not request.user.is_authenticated:
        raise Http404
    practice = get_object_or_404(Practice, pk=pk, user=request.user)
    try:
        filename, mime, body = transcripts.export(practice, fmt)
    except ValueError:
        raise Http404 from None
    response = HttpResponse(body, content_type=f"{mime}; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["Cache-Control"] = "no-store"
    return response


@require_GET
def meeting_ics(request, pk):
    if not request.user.is_authenticated:
        raise Http404
    try:
        meeting = meetings.for_user(request.user, pk)
    except meetings.Meeting.DoesNotExist:
        raise Http404 from None
    body = meetings.ics(meeting)
    response = HttpResponse(body, content_type="text/calendar; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="meeting-{pk}.ics"'
    return response


@require_GET
def health(request):
    return JsonResponse({"ok": True, "service": "buyerrehearsal", "time": now().isoformat()})
