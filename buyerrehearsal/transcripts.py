"""Transcript storage, editing, export and expiry."""

import json
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils.timezone import now

from . import analysis
from .models import Practice, Segment, Transcript

MAX_SEGMENTS = 400
MAX_TEXT = 6000  # the text rehearsal form accepts a single 6000-character paragraph
MAX_TOTAL = 30000


def normalize_segments(segments):
    cleaned = []
    for index, item in enumerate(segments or []):
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        role = item.get("role") if item.get("role") in ("learner", "buyer", "coach") else "learner"
        start = item.get("start_ms")
        end = item.get("end_ms")
        start = int(start) if isinstance(start, (int, float)) and 0 <= start <= 24 * 3600 * 1000 else None
        end = int(end) if isinstance(end, (int, float)) and 0 <= end <= 24 * 3600 * 1000 else None
        if start is None or end is None or end <= start:
            start = end = None
        if len(text) > MAX_TEXT:
            raise ValueError("errors.transcript")
        cleaned.append(
            {
                "order": index,
                "role": role,
                "text": text,
                "start_ms": start,
                "end_ms": end,
                "precision": "segment" if start is not None else "none",
            }
        )
    total = sum(len(item["text"]) for item in cleaned)
    if len(cleaned) > MAX_SEGMENTS or total > MAX_TOTAL:
        raise ValueError("errors.transcript")
    return cleaned


@transaction.atomic
def save(practice, user, segments, lang="en", mode="practice"):
    cleaned = normalize_segments(segments)
    if not cleaned:
        return None
    transcript = Transcript.objects.create(
        practice=practice,
        user=user,
        language=lang,
        mode=mode,
        expires=now() + timedelta(days=int(getattr(settings, "TRANSCRIPT_TTL_DAYS", 30))),
    )
    Segment.objects.bulk_create(
        [Segment(transcript=transcript, **item) for item in cleaned]
    )
    practice.transcript_saved = True
    practice.save(update_fields=["transcript_saved"])
    return transcript


def serialized(practice, lang="en"):
    transcript = getattr(practice, "transcript", None)
    if not transcript:
        return None
    if transcript.expires <= now():
        return None
    return {
        "id": transcript.pk,
        "language": transcript.language,
        "mode": transcript.mode,
        "expires": transcript.expires,
        "segments": [
            {
                "id": segment.pk,
                "role": segment.role,
                "text": segment.text,
                "start_ms": segment.start_ms,
                "end_ms": segment.end_ms,
                "precision": segment.precision,
                "edited_by": segment.edited_by,
            }
            for segment in transcript.segments.all()
        ],
    }


def text_of(practice):
    transcript = getattr(practice, "transcript", None)
    if not transcript or transcript.expires <= now():
        return ""
    return " ".join(
        segment.text for segment in transcript.segments.filter(role="learner")
    )


def recalculate(practice, lang="en"):
    transcript = getattr(practice, "transcript", None)
    if not transcript or transcript.expires <= now():
        raise ValueError("errors.transcript")
    lang = transcript.language or practice.language or lang
    segments = list(transcript.segments.values("role", "text", "start_ms", "end_ms"))
    if sum(len(item["text"]) for item in segments) > MAX_TOTAL:
        raise ValueError("errors.transcript")
    report = dict(practice.report or {})
    counts = dict(report.get("counts") or {})
    metrics = analysis.text_metrics(segments, int(report.get("seconds") or 1), lang)
    for key in ("words", "wpm", "fillers", "examples", "actions", "questions"):
        counts[key] = metrics[key]
    report["counts"] = counts
    report["segments"] = segments
    if report.get("text_input") or not counts.get("voice"):
        counts.pop("wpm", None)
    practice.report = report
    previous = Practice.objects.filter(user_id=practice.user_id, pk__lt=practice.pk).order_by("-pk").first()
    practice.analysis = analysis.analyse_report(report, segments, lang, previous)
    practice.save(update_fields=["report", "analysis"])
    # The very next report uses this attempt as the baseline.
    successor = Practice.objects.filter(user_id=practice.user_id, pk__gt=practice.pk).order_by("pk").first()
    if successor and successor.analysis:
        successor.analysis["compare"] = analysis.compare_reports(
            {**successor.report, "counts": successor.analysis.get("metrics", {})}, practice
        )
        successor.save(update_fields=["analysis"])


@transaction.atomic
def edit_segment(user, segment_id, text, lang="en"):
    segment = Segment.objects.select_for_update().select_related("transcript__practice").filter(
        pk=segment_id, transcript__user=user
    ).first()
    if not segment or segment.transcript.expires <= now():
        raise ValueError("errors.transcript")
    text = str(text or "").strip()
    if not text or len(text) > MAX_TEXT:
        raise ValueError("errors.transcript")
    segment.text = text
    segment.edited_by = "learner"
    segment.edited_at = now()
    segment.save(update_fields=["text", "edited_by", "edited_at"])
    recalculate(segment.transcript.practice, lang)
    return segment.transcript.practice


def export(practice, fmt="txt"):
    transcript = getattr(practice, "transcript", None)
    if not transcript or transcript.expires <= now() or fmt not in ("txt", "json"):
        raise ValueError("errors.transcript")
    segments = list(transcript.segments.all())
    if fmt == "json":
        body = json.dumps(
            {
                "mode": transcript.mode,
                "language": transcript.language,
                "created": transcript.created.isoformat(),
                "expires": transcript.expires.isoformat(),
                "segments": [
                    {
                        "role": item.role,
                        "text": item.text,
                        "start_ms": item.start_ms,
                        "end_ms": item.end_ms,
                        "precision": item.precision,
                        "edited_by": item.edited_by,
                    }
                    for item in segments
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
        return f"transcript-{transcript.pk}.json", "application/json", body
    lines = []
    for item in segments:
        stamp = ""
        if item.start_ms is not None:
            seconds = item.start_ms // 1000
            stamp = f"[{seconds // 60:02d}:{seconds % 60:02d}] "
        lines.append(f"{stamp}{item.role}: {item.text}")
    return f"transcript-{transcript.pk}.txt", "text/plain", "\n".join(lines)


@transaction.atomic
def cleanup_expired(user=None):
    expired = Transcript.objects.filter(expires__lte=now())
    if user is not None:
        expired = expired.filter(user=user)
    for transcript in expired.select_for_update().select_related("practice"):
        delete_for_practice(transcript.practice)


@transaction.atomic
def delete_for_practice(practice):
    # Older reports may contain a cached transcript, quotations and verbatim number tokens.
    data = dict(practice.analysis or {})
    for group in ("strengths", "improvements"):
        data[group] = [{**item, "quote": ""} for item in data.get(group, [])]
    for field in ("promise_word", "new_numbers", "text", "signals"):
        data.get("metrics", {}).pop(field, None)
    practice.analysis = data
    practice.report = {**(practice.report or {}), "segments": []}
    practice.transcript_saved = False
    practice.save(update_fields=["analysis", "report", "transcript_saved"])
    Transcript.objects.filter(practice=practice).delete()
