"""Legacy strict-schema guard used by the ACP fact check.

The web coach lives in ``analysis.py`` and ``rehearsal.py``; this module is kept
because the ACP path and its tests still verify that an invented claim cannot be
shown as an approved suggestion.
"""

import re

from pydantic import BaseModel, ConfigDict, ValidationError

QUESTIONS = {
    "price": "What does your current price include?",
    "incumbent": "Where does your current process take the most time?",
    "timing": "What would need to change for this to become a priority?",
    "sap": "Which operations do you need inside SAP?",
    "risk": "Which risk would you like us to clarify first?",
}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Fact(Strict):
    fact_id: str
    quote: str


class Advice(Strict):
    suggestion: str | None
    keeps: list[Fact]
    changes: list[str]
    ask_back: bool


def question(s):
    brief = s.get("brief", "")
    if isinstance(brief, dict):
        brief = " ".join(brief.values())
    context = (s["attempts"][0]["text"] + " " + brief).lower()
    if "sap" in context:
        return QUESTIONS["sap"]
    if re.search(r"escrow|certif|guarantee|discount|disappear", context):
        return QUESTIONS["risk"]
    if re.search(r"\bpilot\b", s["attempts"][0]["text"], re.IGNORECASE):
        return "How would you measure success in a pilot?"
    return QUESTIONS.get(s.get("kind", "price"), QUESTIONS["price"])


def propose(s):
    quote = s["attempts"][0]["text"]
    if len(quote) > 240 or re.search(
        r"escrow|certif|guarantee|discount|disappear|sap|everything|no problem|always|never",
        quote,
        re.IGNORECASE,
    ):
        return None
    return {
        "suggestion": quote + " " + question(s),
        "keeps": [{"fact_id": "attempt1", "quote": quote}],
        "changes": ["clarify"],
        "ask_back": False,
    }


def checked(s, candidate):
    fallback = {"suggestion": question(s), "ask_back": True, "keeps": [], "changes": []}
    try:
        advice = Advice.model_validate(candidate)
    except ValidationError:
        return fallback
    # Only an exact seller quote and a reviewed question can reach the learner.
    if advice.ask_back or advice.model_dump() != propose(s):
        return fallback
    return advice.model_dump()
