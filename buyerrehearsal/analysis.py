"""Transparent local analysis. Rules, not mind-reading.

The module deliberately refuses to infer personality, emotion, honesty or health.
Every observation points to a phrase or a measured interval, and every missing
signal becomes "unavailable" instead of a negative judgement.
"""

import re

from .content import engine
from .feedback_copy import COPY

STOP = {
    "the", "and", "that", "this", "with", "for", "you", "your", "our", "are", "was",
    "have", "has", "will", "can", "not", "but", "they", "their", "from", "what",
    "и", "в", "на", "с", "что", "как", "это", "не", "мы", "вы", "они", "для",
    "的", "了", "是", "在", "我", "你", "他", "我们", "这个", "那个",
    "que", "los", "las", "una", "por", "para", "con", "del", "como",
    "және", "біз", "сен", "ол", "бұл", "үшін", "мен", "де", "да",
}

QUESTION_START = {
    "en": r"^(what|why|how|when|who|which|where|can|could|would|should|do|does|is|are|will)\b",
    "ru": r"^(что|почему|как|когда|кто|какой|какая|какие|где|можем|может|можно|будет)\b",
    "zh": r"^(什么|为什么|怎么|如何|何时|谁|哪个|哪里|能否|可以|是否)",
    "es": r"^(qué|por qué|cómo|cuándo|quién|cuál|dónde|puede|podemos|sería|hay|es)\b",
    "kk": r"^(не|неге|қалай|қашан|кім|қай|қайда|бола|ала|мүмкін)\b",
}


ACTION = {
    "en": r"\b(send|schedule|meet|check|review|compare|show|call|confirm|share|run|book|email|invite)\b",
    "ru": r"\b(пришл|назнач|встрет|провер|сравн|покаж|позвон|подтверд|подел|запуст|забронир|напиш|приглас)\w*",
    "zh": r"(发送|安排|见面|检查|评审|比较|展示|电话|确认|分享|运行|预订|邮件|邀请|看|讨论|跟进|联系|提供|准备|参加)",
    "es": r"\b(env[ií]a|agenda|reuni[oó]n|revisa|compara|muestra|llama|confirma|comparte|ejecuta|reserva|invita)\w*",
    "kk": r"\b(жібер|белгіле|кездес|тексер|салыстыр|көрсет|қоңырау|раста|бөліс|іске қос|бронда|шақыр)\w*",
}

OWNER = {
    "en": r"\b(i|we|you|my team|our team)\b",
    "ru": r"\b(я|мы|ты|вы|моя команда|наша команда|команда)\b",
    "zh": r"(我|我们|你|你们|团队)",
    "es": r"\b(yo|nosotros|tú|vosotros|mi equipo|nuestro equipo)\b",
    "kk": r"\b(мен|біз|сен|сіз|менің командам|біздің команда)\b",
}

DATE = r"(\b\d{1,2}[:./-]\d{1,2}(?:[:./-]\d{2,4})?\b|\b(today|tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday|next week|this week)\b|сегодня|завтра|понедельник|вторник|сред[ау]|четверг|пятниц[ау]|суббот[ау]|воскресенье|следующ\w+ недел|今天|明天|周[一二三四五六日天]|下周|下周[一二三四五六日天]|hoy|mañana|lunes|martes|miércoles|jueves|viernes|sábado|domingo|próxima semana|бүгін|ертең|дүйсенбі|сейсенбі|сәрсенбі|бейсенбі|жұма|сенбі|жексенбі|келесі апта)"

EXAMPLE = {
    "en": r"\b(for example|for instance|such as|e\.g\.)\b",
    "ru": r"\b(например|к примеру|такие как)\b",
    "zh": r"(例如|比如|像是)",
    "es": r"\b(por ejemplo|como)\b",
    "kk": r"\b(мысалы|сияқты)\b",
}

HEDGE = {
    "en": r"\b(may|might|could|likely|typically|we can check|subject to)\b",
    "ru": r"\b(может|возможно|вероятно|как правило|можем проверить|при условии)\b",
    "zh": r"(可能|也许|通常|可以核实|视情况)",
    "es": r"\b(puede|podría|quizá|normalmente|podemos comprobar|sujeto a)\b",
    "kk": r"\b(мүмкін|болуы мүмкін|әдетте|тексере аламыз|шартты)\b",
}

PROMISE = {
    "en": r"\b(guarantee|guaranteed|always|never|free|discount|100%|promise)\b",
    "ru": r"\b(гарант\w*|всегда|никогда|бесплатн\w*|скидк\w*|100%|обеща\w*)\b",
    "zh": r"(保证|永远|从不|免费|折扣|100%|承诺)",
    "es": r"\b(garantiz\w*|siempre|nunca|gratis|descuento|100%|promet\w*)\b",
    "kk": r"\b(кепіл\w*|әрқашан|ешқашан|тегін|жеңілдік\w*|100%|уәде)\b",
}

FILLER = {
    "en": r"\b(um+|uh+|er+|you know|basically|actually|kind of|sort of)\b",
    "ru": r"\b(э+м+|ну+|как бы|в общем|типа|короче|значит)\b",
    "zh": r"(嗯|那个|就是说|然后呢|其实)",
    "es": r"\b(eh+|este+|o sea|bueno|básicamente|es que)\b",
    "kk": r"\b(ә+й+|мм+|осы|жалпы|былайша|яғни)\b",
}

BECAUSE = {
    "en": r"\b(because|so that|therefore|which means)\b",
    "ru": r"\b(потому что|поэтому|значит|то есть)\b",
    "zh": r"(因为|所以|也就是说|因此)",
    "es": r"\b(porque|así que|por lo tanto|es decir)\b",
    "kk": r"\b(себебі|сондықтан|яғни|осылайша)\b",
}


def normalize(text):
    return " ".join((text or "").lower().replace("ё", "е").split())


def _match(pattern, text):
    return re.search(pattern, text, re.IGNORECASE)


def _words(text):
    return re.findall(r"[\w'’%-]+", text.lower())


def _tokens(text, lang="en"):
    if lang == "zh":
        return re.findall(r"[\u4e00-\u9fff]|[A-Za-z0-9%]+", text.lower())
    return _words(text)


def _word_count(text, lang="en"):
    if lang == "zh":
        return len(re.findall(r"[\u4e00-\u9fff]", text)) + len(re.findall(r"[A-Za-z0-9%]+", text))
    return len(_words(text))


def _relevance(text, item):
    haystack = " ".join(
        [item.get("title", ""), item.get("context", ""), item.get("goal", "")]
        + list(item.get("facts", []))
        + list(item.get("questions", []))
    ).lower()
    source = {
        word for word in _tokens(haystack, "en")
        if len(word) > 2 and word not in STOP
    }
    if re.search(r"[\u4e00-\u9fff]", text):
        source = {word for word in _tokens(haystack, "zh") if word not in STOP}
        words = {word for word in _tokens(text, "zh") if word not in STOP}
        return len(source & words)
    words = {word for word in _tokens(text, "en") if word not in STOP}
    return len(source & words)


def classify(text, lang="en", allowed_numbers=()):
    lang = lang if lang in QUESTION_START else "en"
    lowered = normalize(text)
    sentences = [part.strip() for part in re.split(r"[.!?。！？]+", text) if part.strip()]
    longest = max((_word_count(part, lang) for part in sentences), default=_word_count(text, lang))
    numbers = re.findall(r"\d+(?:[.,]\d+)?%?", text)
    allowed = {str(item).replace(",", ".") for item in allowed_numbers}
    new_numbers = [item for item in numbers if item.replace(",", ".") not in allowed]
    action = _match(ACTION[lang], lowered)
    owner = _match(OWNER[lang], lowered)
    due = _match(DATE, lowered)
    question = "?" in text or "？" in text or bool(_match(QUESTION_START[lang], lowered))
    promise_word = _match(PROMISE[lang], lowered)
    example = bool(_match(EXAMPLE[lang], lowered))
    filler = re.findall(FILLER[lang], lowered)
    return {
        "word_count": _word_count(text, lang),
        "sentences": len(sentences),
        "longest_sentence": longest,
        "question": question,
        "action": action.group(0) if action else None,
        "owner": owner.group(0) if owner else None,
        "due": due.group(0) if due else None,
        "numbers": numbers,
        "new_numbers": new_numbers,
        "promise_word": promise_word.group(0) if promise_word else None,
        "example": example,
        "filler": filler,
        "hedge": bool(_match(HEDGE[lang], lowered)),
        "because": bool(_match(BECAUSE[lang], lowered)),
        "next_step": {
            "action": action.group(0) if action else None,
            "owner": owner.group(0) if owner else None,
            "due": due.group(0) if due else None,
            "status": "proposed" if action else "none",
        },
    }


def _allowed_numbers(item, brief=""):
    text = " ".join([brief] + list(item.get("facts", [])))
    return re.findall(r"\d+(?:[.,]\d+)?%?", text)


def quote_for(text, marker=None):
    parts = [part.strip() for part in re.split(r"(?<=[.!?。！？])\s+", text) if part.strip()]
    if marker:
        for part in parts:
            if re.search(marker, part, re.IGNORECASE):
                return part[:220]
    return (parts[0] if parts else text)[:220]


def score_attempt(text, item, lang="en", brief=""):
    signals = classify(text, lang, _allowed_numbers(item, brief))
    relevance = _relevance(text, item)
    specific = bool(signals["numbers"] or signals["example"])
    safe = not signals["promise_word"] and not signals["new_numbers"]
    content = "strong" if relevance >= 1 and (specific or signals["example"]) else "medium" if relevance >= 1 else "weak"
    tactics = "strong" if signals["question"] and safe else "medium" if relevance >= 1 and safe else "weak"
    if signals["promise_word"]:
        tactics = "weak"
    structure = "strong" if signals["example"] and signals["action"] else "medium" if signals["word_count"] <= 60 and (signals["because"] or signals["question"]) else "weak"
    evidence = []
    if signals["question"]:
        evidence.append("?")
    if signals["action"]:
        evidence.append(signals["action"])
    if signals["owner"]:
        evidence.append(signals["owner"])
    if signals["due"]:
        evidence.append(signals["due"])
    if signals["numbers"]:
        evidence.extend(signals["numbers"][:2])
    if signals["example"]:
        evidence.append("example")
    level = min((content, tactics), key=("weak", "medium", "strong").index)
    return {
        "axes": {
            "content": content,
            "tactics": tactics,
            "structure": structure,
            "delivery": "unavailable",
            "outcome": "strong" if signals["next_step"]["status"] == "proposed" and signals["next_step"]["owner"] and signals["next_step"]["due"] else "medium" if signals["next_step"]["status"] == "proposed" else "weak",
        },
        "level": level,
        "signals": signals,
        "evidence": evidence,
        "quote": quote_for(text, PROMISE[lang]) if signals["promise_word"] else (text.strip().split(".")[0][:220] if text.strip() else ""),
        "next_step": signals["next_step"],
    }


def evaluate_free(text, item, lang="en", brief="", max_words=90, require_question=False):
    rating = score_attempt(text, item, lang, brief)
    signals = rating["signals"]
    ok = (
        signals["word_count"] >= 8
        and signals["word_count"] <= max_words
        and not signals["promise_word"]
        and not signals["new_numbers"]
        and (signals["question"] or signals["action"] or signals["numbers"] or signals["example"])
        and (signals["question"] or not require_question)
    )
    return {"ok": ok, "rating": rating, "signals": signals}


def text_metrics(segments, seconds, lang="en"):
    text = " ".join(seg.get("text", "").strip() for seg in segments if seg.get("role") == "learner").strip()
    signals = classify(text, lang)
    words = _word_count(text, lang)
    return {
        "text": text,
        "words": words,
        "wpm": round(words * 60 / seconds) if seconds and lang != "zh" else None,
        "fillers": len(signals["filler"]),
        "examples": len(re.findall(EXAMPLE[lang], text, re.IGNORECASE)),
        "actions": len(re.findall(ACTION[lang], text, re.IGNORECASE)),
        "questions": text.count("?") + text.count("？"),
        "longest_sentence": signals["longest_sentence"],
        "promise_word": signals["promise_word"],
        "new_numbers": signals["new_numbers"],
        "signals": signals,
    }


def _short(text, size=160):
    text = (text or "").strip()
    return text if len(text) <= size else text[: size - 1].rstrip() + "…"


def _advice(key, quote, start, end, source, confidence="medium", why=None, exercise=None, **extra):
    return {
        "title_key": f"improve.{key}" if not key.startswith(("improve.", "strength.")) else key,
        "quote": _short(quote),
        "start_ms": start,
        "end_ms": end,
        "source": source,
        "confidence": confidence,
        "why_key": why or f"why.{key}",
        "exercise_key": exercise or f"exercise.{key}",
        **extra,
    }


def valid_marks(counts, seconds):
    """Keep bounded sensor events only. No arbitrary data from client arrays is stored."""
    if not isinstance(counts, dict):
        return {}
    limit = seconds * 1000

    def timestamp(value):
        return type(value) is int and 0 <= value <= limit

    result = {}
    hands = counts.get("handMarks")
    if isinstance(hands, list):
        result["handMarks"] = sorted({ms for ms in hands if timestamp(ms)})[:600]
    pauses = counts.get("pauseMarks")
    if isinstance(pauses, list):
        result["pauseMarks"] = [
            [start, end]
            for pair in pauses
            if isinstance(pair, list) and len(pair) == 2
            for start, end in [pair]
            if timestamp(start) and timestamp(end) and end - start >= 1500
        ][:100]
    return result


def _evidence(segment, pattern=None):
    """Quote near the actual match, retaining only the segment's original interval."""
    text = segment.get("text", "").strip()
    match = _match(pattern, text) if pattern else None
    if match and match.end() > 155:
        text = "…" + text[max(0, match.start() - 65):]
    return {
        "quote": _short(text),
        "start": segment.get("start_ms"),
        "end": segment.get("end_ms"),
    }


def _visual_cue(marks, learner, seconds, counts):
    frames = int(counts["frames"])
    if counts["face"] / frames < 0.6:
        return _advice("framing", "", None, None, "video")
    if counts.get("hands") == 0 and frames >= 10:
        return _advice("hands", "", None, None, "video", "low")
    if not counts.get("hands") or not marks:
        return None

    # The detector sees a hand, not what the gesture means. A comparison in the
    # learner's own words gives us a concrete drill to try on the next take.
    contrast = (
        r"\b(versus|instead of|compared (?:to|with)|rather than|between|vs|whereas|or|"
        r"вместо|чем|против|или|раньше|теперь|в отличие|"
        r"frente a|en vez de|antes|en cambio|o|немесе|бұрын|қазір|орнына)\b"
        r"|相[比较]|对比|以前|现在|或者|而是"
    )
    matched = [
        (seg, ms) for seg in learner
        if seg.get("start_ms") is not None and seg.get("end_ms") is not None
        for ms in marks if seg["start_ms"] <= ms <= seg["end_ms"]
    ]
    comparison = next(((seg, ms) for seg, ms in matched if _match(contrast, seg["text"])), None)
    seg, ms = comparison or (matched[0] if matched else ({}, marks[0]))
    return _advice(
        "gesture", _evidence(seg, contrast if comparison else None)["quote"],
        ms, ms, "video", "medium",
        exercise="exercise.contrast" if comparison else "exercise.gesture",
    )


def analyse_report(report, segments, lang="en", previous=None):
    seconds = max(1, int(report.get("seconds") or 1))
    text_only = bool(report.get("text_input"))
    counts = {} if text_only else report.get("counts") or {}
    learner = []
    for segment in segments or []:
        if segment.get("role") != "learner" or not segment.get("text", "").strip():
            continue
        start, end = segment.get("start_ms"), segment.get("end_ms")
        if text_only or not (
            type(start) is int and type(end) is int and 0 <= start < end <= seconds * 1000
        ):
            segment = {**segment, "start_ms": None, "end_ms": None}
        learner.append(segment)

    # Browser word counts, English-only regexes and combined speaker transcripts
    # are not the source of truth. Keep the same language and rules after edits.
    metrics = text_metrics(learner, seconds, lang)
    text = metrics["text"]
    voice = bool(counts.get("voice") or counts.get("volume") or counts.get("pitch"))
    frames = int(counts.get("frames") or 0)
    face = int(counts.get("face") or 0)
    video = "unavailable"
    if not counts.get("cameraOff") and 0 <= face <= frames and frames and "face" in counts:
        video = "available" if face / frames >= 0.6 else "partial"
    if video != "unavailable":
        for key in ("face", "frames", "hands", "handTime", "brows", "motion", "body"):
            if key in counts:
                metrics[key] = counts[key]
    if voice:
        for key in ("pauses", "pauseTime", "pitch", "volume", "brightness"):
            if key in counts:
                metrics[key] = counts[key]
    else:
        metrics["wpm"] = None
    if not text:
        for key in ("words", "wpm", "fillers", "examples", "actions", "questions", "longest_sentence"):
            metrics[key] = None
    pulse = report.get("pulse") if not text_only else None
    pulse_ok = bool(pulse and pulse.get("bpm") and pulse.get("coverage", 0) >= 0.7)
    if pulse_ok:
        metrics["pulse"] = pulse["bpm"]
    channels = {
        "text": "available" if text else "unavailable",
        "voice": "available" if voice else "unavailable",
        "video": video,
        "pulse": "available" if pulse_ok else "unavailable",
    }

    def first(pattern):
        return next((seg for seg in learner if _match(pattern, seg["text"])), None)

    strengths = []
    improvements = []

    def strength(key, seg, pattern=None):
        evidence = _evidence(seg, pattern)
        strengths.append({
            "title_key": "strength." + key, "quote": evidence["quote"],
            "start_ms": evidence["start"], "end_ms": evidence["end"],
            "source": "text", "confidence": "medium",
        })

    def suggest(key, seg, pattern=None, **kwargs):
        improvements.append(_advice(key, source="text", **_evidence(seg, pattern), **kwargs))

    question = first(r"[?？]")
    if question:
        strength("question_live", question, r"[?？]")
    example = first(EXAMPLE[lang])
    if example:
        strength("specific", example, EXAMPLE[lang])
    action = next((seg for seg in reversed(learner) if _match(ACTION[lang], seg["text"])), None)
    complete_step = action and _match(OWNER[lang], action["text"]) and _match(DATE, action["text"])
    if complete_step:
        strength("next", action, ACTION[lang])

    marks = valid_marks(counts, seconds)
    if voice and counts.get("pauses") and marks.get("pauseMarks"):
        # Exclude time in which the other party was talking.
        pause = next(((a, b) for a, b in marks["pauseMarks"] if not any(
            seg.get("role") in ("buyer", "coach")
            and seg.get("start_ms") is not None and seg.get("end_ms") is not None
            and seg["start_ms"] < b and seg["end_ms"] > a for seg in segments
        )), None)
        if pause:
            strengths.insert(0, {
                "title_key": "strength.pause", "quote": "", "start_ms": pause[0],
                "end_ms": pause[1], "source": "voice", "confidence": "medium",
            })

    promise = first(PROMISE[lang])
    if promise:
        suggest("promise", promise, PROMISE[lang])
    filler = first(FILLER[lang])
    if filler:
        suggest("filler", filler, FILLER[lang])
    if video != "unavailable":
        cue = _visual_cue(marks.get("handMarks"), learner, seconds, counts)
        if cue:
            improvements.append(cue)
    if metrics["wpm"] and metrics["wpm"] > 170 and seconds >= 15:
        improvements.append(_advice("pace", "", None, None, "voice"))
    if voice and counts.get("pauses") == 0 and seconds >= 20:
        improvements.append(_advice("pause", "", None, None, "voice"))
    long_segment = next((seg for seg in learner if classify(seg["text"], lang)["longest_sentence"] > 45), None)
    if long_segment and lang != "zh":
        suggest("length", long_segment)
    if text and not example and not metrics["signals"]["numbers"]:
        suggest("no_example", learner[0], why="why.example")
    if text and not complete_step:
        suggest("next", action or learner[-1], ACTION[lang])

    preferred = {
        "presence": ("framing", "gesture", "hands"),
        "delivery": ("pace", "pause", "filler"),
        "negotiation": ("promise", "next"),
        "structure": ("length", "no_example"),
    }.get(report.get("focus"), ())
    improvements.sort(key=lambda item: item["title_key"].split(".")[-1] not in preferred)
    improvements = improvements[:3]
    strengths = strengths[:2]
    if report.get("consent", {}).get("transcript") is not True:
        for item in strengths + improvements:
            item["quote"] = ""

    partial = any(channels[channel] != "available" for channel in ("text", "voice", "video"))
    if text_only:
        summary_key = "summary.text_only"
    elif not text:
        if voice and video != "unavailable":
            summary_key = "summary.no_transcript"
        elif voice:
            summary_key = "summary.voice_only"
        else:
            summary_key = "summary.video_only" if video != "unavailable" else "summary.silent"
    elif report.get("mode_key") == "live":
        summary_key = "summary.live"
    else:
        summary_key = "summary.partial" if partial else "summary.practice"

    # Never persist text-derived raw strings such as phone numbers in metrics.
    metrics = {key: value for key, value in metrics.items() if value is None or type(value) in (int, float)}
    limits = _limits(channels)
    if lang == "zh" and text:
        limits.append("limits.zh_units")
    return {
        "summary_key": summary_key, "channels": channels, "metrics": metrics,
        "strengths": strengths, "improvements": improvements, "outcome": "practice",
        "compare": compare_reports({**report, "counts": metrics}, previous),
        "plan": plan_from(improvements) if improvements else [],
        "limits": limits,
    }


def _limits(channels):
    result = []
    if channels["video"] == "unavailable":
        result.append("limits.video")
    if channels["voice"] == "unavailable":
        result.append("limits.voice")
    if channels["pulse"] == "unavailable":
        result.append("limits.pulse")
    if channels["text"] == "unavailable":
        result.append("limits.text")
    return result


def plan_from(improvements):
    plan = []
    for offset, item in enumerate(improvements[:3]):
        plan.append({
            "day": [0, 3, 7][offset],
            "title_key": item["title_key"],
            "exercise_key": item["exercise_key"],
        })
    if not plan:
        plan.append({"day": 0, "title_key": "strength.specific", "exercise_key": "exercise.example"})
    return plan


def compare_reports(current, previous):
    if not previous:
        return {"available": False, "reason": "compare.first"}
    old = previous.report if hasattr(previous, "report") else previous
    old = old or {}
    current_counts = current.get("counts") or {}
    previous_metrics = (getattr(previous, "analysis", None) or {}).get("metrics")
    old_counts = previous_metrics or old.get("counts") or {}
    comparable = (
        all(current.get(key, "") == old.get(key, "") for key in (
            "mode_key", "language", "focus", "scenario"
        ))
        and normalize(current.get("goal")) == normalize(old.get("goal"))
        and bool(current.get("text_input")) == bool(old.get("text_input"))
    )
    deltas = {}
    if comparable:
        for key in ("wpm", "pauses", "fillers", "examples"):
            if key in ("wpm", "pauses") and current.get("text_input"):
                continue
            if type(current_counts.get(key)) in (int, float) and type(old_counts.get(key)) in (int, float):
                deltas[key] = round(current_counts[key] - old_counts[key], 1)
    return {"available": True, "comparable": comparable and bool(deltas), "deltas": deltas}


def rehearsal_debrief(state, item, lang="en"):
    attempts = state.get("attempts") or []
    last = attempts[-1]["rating"] if attempts else None
    strengths = []
    improvements = []
    if last:
        signals = last["signals"]
        if signals["question"]:
            strengths.append({"title_key": "strength.question", "quote": last.get("quote", "")})
        if signals["example"] or signals["numbers"]:
            strengths.append({"title_key": "strength.specific", "quote": last.get("quote", "")})
        if signals["next_step"]["action"]:
            strengths.append({"title_key": "strength.next", "quote": last.get("quote", "")})
        if signals["word_count"] <= 45 and len(strengths) < 2:
            strengths.append({"title_key": "strength.short", "quote": last.get("quote", "")})
        if signals["promise_word"]:
            improvements.append({"title_key": "improve.promise", "quote": last.get("quote", ""),
                                 "why_key": "why.promise", "exercise_key": "exercise.next"})
        if not signals["question"]:
            improvements.append({"title_key": "improve.clarify", "quote": last.get("quote", ""),
                                 "why_key": "why.clarify", "exercise_key": "exercise.clarify"})
        if not signals["next_step"]["action"]:
            improvements.append({"title_key": "improve.next", "quote": last.get("quote", ""),
                                 "why_key": "why.next", "exercise_key": "exercise.next"})
        if not signals["example"] and not signals["numbers"]:
            improvements.append({"title_key": "improve.vague", "quote": last.get("quote", ""),
                                 "why_key": "why.vague", "exercise_key": "exercise.example"})
        if signals["word_count"] > 60:
            improvements.append({"title_key": "improve.length", "quote": last.get("quote", ""),
                                 "why_key": "why.length", "exercise_key": "exercise.short"})
    return {
        "outcome": state.get("outcome") or "proposed",
        "summary_key": f"summary.{state.get('outcome') or 'proposed'}",
        "strengths": strengths[:2],
        "improvements": improvements[:3],
        "axes": last["axes"] if last else {},
        "next_step": state.get("next_step") or {"action": None, "owner": None, "due": None, "status": "none"},
        "channels": {"text": "available", "voice": "unavailable", "video": "unavailable", "pulse": "unavailable"},
        "plan": plan_from(improvements[:3]),
        "local": True,
    }


def localize_analysis(analysis, lang="en"):
    """Attach UI-language strings to an analysis stored as stable keys."""
    if not analysis:
        return analysis
    data = {**engine(lang), **COPY.get(lang, COPY["en"])}
    result = dict(analysis)
    result["summary"] = data.get(analysis.get("summary_key", ""), analysis.get("summary_key", ""))
    result["strengths"] = [
        {**item, "title": data.get(item.get("title_key", ""), item.get("title_key", ""))}
        for item in analysis.get("strengths", [])
    ]
    result["improvements"] = [
        {
            **item,
            "title": data.get(item.get("title_key", ""), item.get("title_key", "")),
            "why": data.get(item.get("why_key", ""), item.get("why_key", "")),
            "exercise": data.get(item.get("exercise_key", ""), item.get("exercise_key", "")),
        }
        for item in analysis.get("improvements", [])
    ]
    result["plan"] = [
        {
            **item,
            "title": data.get(item.get("title_key", ""), item.get("title_key", "")),
            "exercise": data.get(item.get("exercise_key", ""), item.get("exercise_key", "")),
        }
        for item in analysis.get("plan", [])
    ]
    result["limits"] = [data.get(key, key) for key in analysis.get("limits", [])]
    return result


def localize_rehearsal_debrief(debrief, lang="en"):
    if not debrief:
        return debrief
    data = engine(lang)
    result = dict(debrief)
    result["summary"] = data.get(debrief.get("summary_key", ""), debrief.get("summary_key", ""))
    for group in ("strengths", "improvements"):
        result[group] = [
            {
                **item,
                "title": data.get(item.get("title_key", ""), item.get("title_key", "")),
                "why": data.get(item.get("why_key", ""), ""),
                "exercise": data.get(item.get("exercise_key", ""), ""),
            }
            for item in debrief.get(group, [])
        ]
    result["plan"] = [
        {
            **item,
            "title": data.get(item.get("title_key", ""), item.get("title_key", "")),
            "exercise": data.get(item.get("exercise_key", ""), ""),
        }
        for item in debrief.get("plan", [])
    ]
    return result
