"""Skill lessons built from the same scenarios as the rehearsal engine."""

import random
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils.timezone import now

from . import analysis
from .content import CONTENT_VERSION, LESSONS, lesson_meta, lesson_spec, scenario
from .i18n import t
from .models import Profile, Receipt

TASKS = 5


def _rng(index, step):
    return random.Random(index * 97 + step * 13 + 5)


def _shuffled(index, items):
    items = list(items)
    _rng(index, 2).shuffle(items)
    return items


def tasks(index, lang="en"):
    spec = lesson_spec(index)
    item = scenario(spec["scenario"], lang)
    fragments = _shuffled(index, item["model"])
    return [
        {
            "type": "choice",
            "prompt": t(lang, "lesson.diagnose"),
            "options": item["concerns"],
        },
        {
            "type": "choice",
            "prompt": t(lang, "lesson.clarify"),
            "options": item["clarifiers"],
        },
        {
            "type": "order",
            "prompt": t(lang, "lesson.order"),
            "fragments": fragments,
        },
        {
            "type": "choice",
            "prompt": t(lang, "lesson.hedge"),
            "options": item["hedges"],
        },
        {
            "type": "text",
            "prompt": t(lang, "lesson.free_prompt"),
            "timer": 60,
        },
    ]


def lesson(index, lang="en"):
    if index not in range(len(LESSONS)):
        raise ValueError("lesson.unknown")
    spec = lesson_spec(index)
    item = scenario(spec["scenario"], lang)
    meta = lesson_meta(index, lang)
    return {
        **meta,
        "title": meta["title"],
        "skill_name": t(lang, f"lesson.skill.{spec['skill']}"),
        "module_name": t(lang, f"module.{index // 3}"),
        "items": tasks(index, lang),
        "goal": item["goal"],
        "context": item["context"],
        "facts": item["facts"],
        "constraints": item["constraints"],
        "questions": item["questions"],
        "line": item["opening"],
        "repeat": index >= 12,
        "constraint": t(lang, "lesson.constraint_short") if index >= 12 else "",
    }


def _expected_order(index, lang):
    spec = lesson_spec(index)
    item = scenario(spec["scenario"], lang)
    shuffled = _shuffled(index, item["model"])
    return [shuffled.index(text) for text in item["model"]]


def _step_result(index, step, payload, lang):
    spec = lesson_spec(index)
    item = scenario(spec["scenario"], lang)
    kind = ("diagnose", "clarify", "order", "hedge", "free")[step]
    if step == 0:
        value = payload.get("choice")
        ok = value == item["concern_ok"]
        example = item["concerns"][item["concern_ok"]]
    elif step == 1:
        value = payload.get("choice")
        ok = value == item["clarifier_ok"]
        example = item["clarifiers"][item["clarifier_ok"]]
    elif step == 2:
        value = payload.get("order") or []
        ok = list(value) == _expected_order(index, lang)
        example = " ".join(item["model"])
    elif step == 3:
        value = payload.get("choice")
        ok = value == item["hedge_ok"]
        example = item["hedges"][item["hedge_ok"]]
    else:
        text = str(payload.get("text") or "").strip()[:600]
        result = analysis.evaluate_free(
            text,
            item,
            lang,
            str(payload.get("brief") or ""),
            max_words=35 if index >= 12 else 90,
            require_question=index >= 12,
        )
        ok = result["ok"]
        example = " ".join(item["model"])
        if not ok:
            reasons = []
            signals = result["signals"]
            if signals["promise_word"]:
                reasons.append(analysis.engine(lang)["improve.promise"])
            if not signals["question"]:
                reasons.append(analysis.engine(lang)["improve.clarify"])
            if not signals["numbers"] and not signals["example"]:
                reasons.append(analysis.engine(lang)["improve.vague"])
            if signals["word_count"] > 90:
                reasons.append(analysis.engine(lang)["improve.length"])
            why = " ".join(reasons) or t(lang, "lesson.explain.free.bad")
            return ok, why, example, result
    why_key = f"lesson.explain.{kind}.{'ok' if ok else 'bad'}"
    return ok, t(lang, why_key), example, None


@transaction.atomic
def submit(user, index, step, payload, key, lang="en", elapsed=None):
    if index not in range(len(LESSONS)) or step not in range(TASKS):
        raise ValueError("lesson.unknown")
    profile = Profile.objects.select_for_update().get(user=user)
    _, fresh = Receipt.objects.get_or_create(
        user=user,
        chat=f"lesson:{index}",
        key=key,
        defaults={"expires": now() + timedelta(days=1)},
    )
    progress = profile.progress
    item = progress.setdefault("lessons", {}).setdefault(
        str(index), {"step": 0, "wrong": [], "runs": 0, "history": []}
    )
    if item.get("step", 0) >= TASKS:
        item["step"] = 0
        item["wrong"] = []
    if not fresh or item.get("step", 0) != step:
        return {"progress": progress, "stale": True}
    ok, why, example, evaluated = _step_result(index, step, payload, lang)
    if ok:
        item["step"] = step + 1
    elif step not in item["wrong"]:
        item["wrong"].append(step)
    item.setdefault("history", []).append({"step": step, "ok": ok, "at": now().isoformat()})
    item["history"] = item["history"][-20:]
    item["version"] = CONTENT_VERSION
    local_today = now().astimezone(ZoneInfo(profile.zone or "UTC")).date()
    done = item["step"] == TASKS
    if done:
        item["runs"] = item.get("runs", 0) + 1
        item["score"] = max(0, 100 - 20 * len(item["wrong"]))
        item["mastery"] = min(3, item.get("mastery", 0) + 1) if item["score"] >= 80 else 0
        item["due"] = str(local_today + timedelta(days=[1, 1, 3, 7][min(3, item["mastery"])]))
        item["step"] = 0
        item["wrong"] = []
        days = progress.setdefault("days", [])
        today = str(local_today)
        if today not in days:
            days.append(today)
    progress["current"] = (
        min(index + 1, len(LESSONS) - 1) if done and item.get("score", 0) >= 80 else index
    )
    profile.progress = progress
    profile.save(update_fields=["progress"])
    result = {
        "ok": ok,
        "done": done,
        "progress": progress,
        "why": why,
        "example": example,
        "skill": lesson_spec(index)["skill"],
    }
    if evaluated:
        result["signals"] = evaluated["signals"]
    if elapsed is not None and elapsed > 60 and step == 4:
        result["note"] = t(lang, "lesson.timer", n=60)
    return result