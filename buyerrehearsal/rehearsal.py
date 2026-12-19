"""Multi-turn local rehearsal engine with explicit, testable branching."""

import time
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils.timezone import now

from . import analysis
from .content import SCENARIO_IDS, engine, scenario
from .models import Profile, Receipt, Rehearsal

LEGACY = {"price": "procurement_discount", "incumbent": "incumbent_switch", "timing": "scope_timeline"}
MAX_TURNS = 6


def _turn(role, text):
    return {"role": role, "text": text, "at": int(time.time() * 1000)}


def _buyer_reaction(state, signals):
    item = state["_item"]
    data = engine(state["lang"])
    stage = state["stage"]
    if stage == "opening":
        if signals["promise_word"]:
            line = data["buyer_promise"].format(probe=item["probe"])
        elif signals["question"] or signals["example"] or signals["numbers"]:
            line = data["buyer_clarify"].format(reveal=item["reveal"])
        else:
            line = data["buyer_pushback"].format(pushback=item["pushback"])
        state["stage"] = "probe"
        return line
    if stage == "probe":
        if signals["promise_word"]:
            line = data["react_promise"].format(objection=item["objection"])
        elif signals["question"]:
            line = data["react_question"].format(reveal=item["reveal"]) + " " + item["objection"]
        elif signals["example"] or signals["numbers"]:
            line = data["react_specific"].format(objection=item["objection"])
        else:
            line = data["react_vague"].format(objection=item["objection"])
        state["stage"] = "objection"
        return line
    if stage == "objection":
        if signals["promise_word"]:
            line = data["react_promise"].format(objection=item["objection"])
        elif signals["question"]:
            line = data["react_question"].format(reveal=item["reveal"])
        elif signals["example"] or signals["numbers"]:
            line = data["react_specific"].format(objection=item["objection"])
        else:
            line = data["react_vague"].format(objection=item["objection"])
        state["stage"] = "close"
        return line + " " + data["closing"]
    # close
    step = signals["next_step"]
    safe = not signals["promise_word"] and not signals["new_numbers"]
    if step["action"] and step["owner"] and step["due"] and safe:
        state["outcome"] = "accepted"
        step["status"] = "accepted"
        line = data["accept"].format(person=item["buyer"])
    elif step["action"] and safe:
        state["outcome"] = "proposed"
        step["status"] = "proposed"
        line = data["conditional"]
    else:
        state["outcome"] = "declined"
        step["status"] = "declined"
        line = data["decline"] if not signals["promise_word"] else data["no_commit"]
    state["next_step"] = step
    state["stage"] = "done"
    return line


def advance(state, command, text="", scenario_id="", brief=None, lang="en", candidate=None):
    if command == "start":
        scenario_id = LEGACY.get(scenario_id, scenario_id or "pitch_60")
        if scenario_id not in SCENARIO_IDS:
            raise ValueError("scenario.unknown")
        item = scenario(scenario_id, lang)
        starts = {
            "id": scenario_id,
            "lang": lang,
            "brief": brief or {},
            "stage": "opening",
            "turns": [_turn("buyer", item["opening"])],
            "attempts": [],
            "objection": item["objection"],
            "outcome": None,
            "next_step": {"action": None, "owner": None, "due": None, "status": "none"},
            "advices": [],
            "retried": False,
            "constraint": False,
            "rubric_version": "local-2",
            "started": now().isoformat(),
        }
        return starts
    if not state:
        raise ValueError("practice.no_session")
    item = scenario(state["id"], state["lang"])
    state["_item"] = item
    stage = state.get("stage")
    if command == "say":
        text = (text or "").strip()
        if not text:
            raise ValueError("practice.empty")
        if len(text) > 600:
            raise ValueError("practice.too_long")
        if stage not in ("opening", "probe", "objection", "close"):
            raise ValueError("practice.step_unavailable")
        if len(state.get("attempts", [])) >= MAX_TURNS:
            raise ValueError("practice.turn_limit")
        rating = analysis.score_attempt(text, item, state["lang"], str(state.get("brief") or ""))
        state["turns"].append(_turn("seller", text))
        state["attempts"].append({"text": text, "rating": rating, "at": int(time.time() * 1000)})
        line = _buyer_reaction(state, rating["signals"])
        state["turns"].append(_turn("buyer", line))
    elif command == "coach":
        if stage not in ("opening", "probe", "objection", "close"):
            raise ValueError("practice.step_unavailable")
        if stage == "objection":
            suggestion = " ".join(item["model"][:2])
        elif stage == "close":
            suggestion = item["model"][-1]
        else:
            suggestion = item["clarifiers"][item["clarifier_ok"]]
        state.setdefault("advices", []).append({"stage": stage, "text": suggestion})
        state["turns"].append(_turn("coach", suggestion))
    elif command == "retry":
        if stage != "done" or state.get("retried"):
            raise ValueError("practice.retry_unavailable")
        state["retried"] = True
        state["constraint"] = True
        state["stage"] = "objection"
        state["outcome"] = None
        state["next_step"] = {"action": None, "owner": None, "due": None, "status": "none"}
        state["turns"].append(_turn("buyer", item["objection"]))
    elif command == "finish":
        if not state.get("attempts"):
            raise ValueError("practice.finish_unavailable")
        if stage != "done":
            last = state["attempts"][-1]["rating"]["signals"]["next_step"]
            state["next_step"] = last
            state["outcome"] = "proposed" if last.get("action") else "declined"
            state["stage"] = "done"
    else:
        raise ValueError("practice.command_unavailable")
    state.pop("_item", None)
    return state


@transaction.atomic
def deliver(user, chat, key, command, text="", scenario_id="pitch_60", brief=None, lang="en",
            candidate=None, skip_duplicate=False):
    profile = Profile.objects.select_for_update().get(user=user)
    ts = now()
    qs = Rehearsal.objects.filter(user=user, chat=chat)
    qs.filter(expires__lte=ts).delete()
    current = qs.first()
    state = current.data if current else {}
    if not key or len(key) > 96 or not chat or len(chat) > 150:
        raise ValueError("practice.no_event")
    Receipt.objects.filter(user=user, chat=chat, expires__lte=ts).delete()
    _, fresh = Receipt.objects.get_or_create(
        user=user, chat=chat, key=key, defaults={"expires": ts + timedelta(days=1)}
    )
    if not fresh:
        return None if skip_duplicate else state
    if command == "reset":
        qs.delete()
        return {}
    if len(text or "") > 600:
        raise ValueError("practice.too_long")
    if command == "start" and brief:
        if not isinstance(brief, dict):
            raise ValueError("practice.brief_invalid")
        cleaned = {key: str(brief.get(key, "")).strip()[:80] for key in ("company", "product", "buyer")}
        if sum(map(len, cleaned.values())) > 400:
            raise ValueError("practice.brief_invalid")
        brief = {key: value for key, value in cleaned.items() if value}
    try:
        state = advance(state, command, text, scenario_id, brief, lang, candidate)
    except ValueError as exc:
        if not skip_duplicate:
            raise
        return {"error": str(exc)}
    expires = ts + timedelta(days=1) if command == "start" else current.expires
    if command == "start":
        qs.filter().delete()
    qs.update_or_create(defaults={"data": state, "expires": expires}, user=user, chat=chat)
    progress = profile.progress
    if command == "start":
        tried = progress.setdefault("scenarios", [])
        if state["id"] not in tried:
            tried.append(state["id"])
        progress["scenario_last"] = state["id"]
    if command in ("say", "finish", "retry") and state.get("stage") == "done":
        days = progress.setdefault("days", [])
        today = str(now().astimezone(ZoneInfo(profile.zone or "UTC")).date())
        if today not in days:
            days.append(today)
    profile.progress = progress
    profile.save(update_fields=["progress"])
    return state


def public_chat(state, ui_lang="en"):
    if not state or "id" not in state:
        return {}
    data = dict(state)
    if data.get("stage") == "done" or data.get("outcome"):
        item = scenario(data["id"], data["lang"])
        data["debrief"] = analysis.localize_rehearsal_debrief(
            analysis.rehearsal_debrief(data, item), ui_lang
        )
    meta = scenario(data["id"], data["lang"])
    data["meta"] = {
        key: meta[key] for key in ("id", "title", "role", "context", "goal", "constraints", "facts", "questions", "buyer")
    }
    return data


def chat_reply(event):
    profile = (
        Profile.objects.select_related("user")
        .filter(user_id=event.owner, user__is_active=True)
        .first()
    )
    if not profile:
        return None
    head, *rest = event.text.split(maxsplit=1)
    command = head.lower()
    lang = profile.practice_language or "en"
    scenario_id = ""
    text = ""
    if command == "start":
        scenario_id = rest[0].strip().lower() if rest else "pitch_60"
        scenario_id = LEGACY.get(scenario_id, scenario_id)
        if scenario_id not in SCENARIO_IDS:
            return "Choose: " + ", ".join(f"start {item}" for item in SCENARIO_IDS[:5]) + "."
    elif command == "say":
        text = rest[0] if rest else ""
    elif command not in {"coach", "retry", "finish", "reset"}:
        command = "say"
        text = event.text
    if command == "say" and not text:
        return "Say something after the buyer's question."
    try:
        state = deliver(
            profile.user,
            "acp:" + event.chat,
            event.msg_id,
            command,
            text=text,
            scenario_id=scenario_id or "pitch_60",
            lang=lang,
            skip_duplicate=True,
        )
    except ValueError as exc:
        return str(exc) + " Send reset, then start."
    if state is None:
        return None
    if "error" in state:
        return state["error"] + " Send reset, then start."
    if not state:
        return "Rehearsal cleared. Start again with start pitch_60."
    if state["stage"] == "done":
        public = public_chat(state, profile.language)
        debrief = public.get("debrief", {})
        lines = [debrief.get("summary", "Debrief")]
        for idx, attempt in enumerate(state.get("attempts", []), 1):
            rating = attempt["rating"]
            lines.append(f"Attempt {idx} · {rating['level']}")
            lines.append(" · ".join(f"{key}: {value}" for key, value in rating["axes"].items()))
        step = state.get("next_step", {})
        if step.get("action"):
            lines.append(f"Next step: {step['action']} · {step.get('owner') or '—'} · {step.get('due') or '—'} ({step.get('status')})")
        lines.append("Retry with retry or start a new scenario.")
        return "\n".join(lines)
    return state["turns"][-1]["text"]