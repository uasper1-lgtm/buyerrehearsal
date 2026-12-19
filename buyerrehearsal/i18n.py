"""Small, explicit translation layer shared by the server and the JSON catalogs."""

import json
from functools import cache
from pathlib import Path

LOCALES_DIR = Path(__file__).resolve().parent / "static" / "locales"
LANGUAGES = {
    "en": "English",
    "ru": "Русский",
    "zh": "中文",
    "es": "Español",
    "kk": "Қазақша",
}
DEFAULT = "en"


def normalize(value):
    value = (value or "").strip().lower().replace("_", "-")
    if value in LANGUAGES:
        return value
    head = value.split("-")[0]
    return head if head in LANGUAGES else DEFAULT


@cache
def catalog(lang):
    lang = normalize(lang)
    data = json.loads((LOCALES_DIR / f"{DEFAULT}.json").read_text(encoding="utf-8"))
    if lang != DEFAULT:
        data.update(json.loads((LOCALES_DIR / f"{lang}.json").read_text(encoding="utf-8")))
    return data


def t(lang, key, **params):
    text = catalog(lang).get(key) or catalog(DEFAULT).get(key) or key
    if params:
        try:
            return text.format(**params)
        except (KeyError, IndexError, ValueError):
            return text
    return text


def language_choices():
    return [{"id": key, "name": name} for key, name in LANGUAGES.items()]


def localize(lang, pairs):
    """Resolve ``{key: params}`` mappings without letting one bad key break a page."""
    return {key: t(lang, key, **(params or {})) for key, params in pairs.items()}