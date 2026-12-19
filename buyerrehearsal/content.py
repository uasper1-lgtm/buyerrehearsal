"""Original scenario and lesson content, keyed by stable internal ids."""

import json
from functools import cache
from pathlib import Path

from .i18n import DEFAULT, LANGUAGES, normalize

CONTENT_DIR = Path(__file__).resolve().parent / "content" / "scenarios"

CONTENT_VERSION = "2026.12.19"

SCENARIO_IDS = [
    "pitch_60",
    "procurement_discount",
    "incumbent_switch",
    "budget_defense",
    "tech_skeptic_demo",
    "team_pitch",
    "scope_timeline",
    "salary_partnership",
    "hostile_qa",
    "unclear_question",
    "next_step_close",
    "discovery_renewal",
]

# 6 modules x 3 lessons. Lessons can revisit a scenario with a different skill focus.
LESSONS = [
    {"index": 0, "scenario": "pitch_60", "skill": "structure"},
    {"index": 1, "scenario": "team_pitch", "skill": "structure"},
    {"index": 2, "scenario": "discovery_renewal", "skill": "negotiation"},
    {"index": 3, "scenario": "procurement_discount", "skill": "negotiation"},
    {"index": 4, "scenario": "incumbent_switch", "skill": "negotiation"},
    {"index": 5, "scenario": "salary_partnership", "skill": "negotiation"},
    {"index": 6, "scenario": "tech_skeptic_demo", "skill": "evidence"},
    {"index": 7, "scenario": "scope_timeline", "skill": "evidence"},
    {"index": 8, "scenario": "budget_defense", "skill": "evidence"},
    {"index": 9, "scenario": "hostile_qa", "skill": "composure"},
    {"index": 10, "scenario": "unclear_question", "skill": "composure"},
    {"index": 11, "scenario": "next_step_close", "skill": "close"},
    {"index": 12, "scenario": "pitch_60", "skill": "evidence"},
    {"index": 13, "scenario": "procurement_discount", "skill": "close"},
    {"index": 14, "scenario": "tech_skeptic_demo", "skill": "evidence"},
    {"index": 15, "scenario": "incumbent_switch", "skill": "structure"},
    {"index": 16, "scenario": "budget_defense", "skill": "evidence"},
    {"index": 17, "scenario": "next_step_close", "skill": "close"},
]

MODULES = [
    {"key": "module.0", "skills": ["structure"]},
    {"key": "module.1", "skills": ["negotiation"]},
    {"key": "module.2", "skills": ["evidence"]},
    {"key": "module.3", "skills": ["composure"]},
    {"key": "module.4", "skills": ["evidence", "structure"]},
    {"key": "module.5", "skills": ["close"]},
]


@cache
def bundle(lang):
    lang = normalize(lang)
    if lang not in LANGUAGES:
        lang = DEFAULT
    return json.loads((CONTENT_DIR / f"{lang}.json").read_text(encoding="utf-8"))


def engine(lang):
    return bundle(lang)["engine"]


def scenario(scenario_id, lang="en"):
    data = bundle(lang)["scenarios"].get(scenario_id)
    if data is None:
        data = bundle(DEFAULT)["scenarios"][scenario_id]
    data = dict(data)
    data["id"] = scenario_id
    return data


def scenario_list(lang="en"):
    return [scenario(item, lang) for item in SCENARIO_IDS]


def scenario_meta(scenario_id, lang="en"):
    item = scenario(scenario_id, lang)
    return {
        key: item[key]
        for key in (
            "id",
            "title",
            "role",
            "context",
            "goal",
            "constraints",
            "facts",
            "questions",
            "difficulty",
            "focus",
        )
    }


def lesson_spec(index):
    return LESSONS[index]


def lesson_meta(index, lang="en"):
    spec = LESSONS[index]
    item = scenario(spec["scenario"], lang)
    return {
        "index": index,
        "scenario": spec["scenario"],
        "skill": spec["skill"],
        "title": item["title"],
        "module": index // 3,
        "context": item["context"],
        "goal": item["goal"],
        "version": CONTENT_VERSION,
    }


def all_lesson_meta(lang="en"):
    return [lesson_meta(index, lang) for index in range(len(LESSONS))]