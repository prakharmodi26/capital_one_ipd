"""Versioned answer-card schemas, validation and guideline hashing."""

from __future__ import annotations

import hashlib
import re

from jsonschema import Draft202012Validator

CARD_VERSION = "card-meta-2"
MANUAL_CARD_VERSION = "card-meta-3"
# Five fixed scores in percent. 100 means the guideline's desired condition, 0 its contrary. Keys of "anchors".
SCORES = ["100", "75", "50", "25", "0"]
# What a model may answer for a score5 criterion. The score is the first token of the value, so its probability is
# exact. The two extras are separate non-score answers and are never mapped to a number.
SCORE5_ANSWERS = SCORES + ["cannot_assess", "not_applicable"]
WEIGHTS = ["high", "medium", "low"]
# Mapping from the first card version (importance and levels), used when old cards are opened.
_OLD_WEIGHT = {"must": "high", "important": "medium", "nice_to_have": "low"}
_OLD_LEVEL = {
    "clearly_yes": "100",
    "mostly_yes": "75",
    "mixed": "50",
    "mostly_not": "25",
    "clearly_not": "0",
}
MOOD_ANSWERS = ["present", "absent", "cannot_tell"]
# Adding another answer type later means: add its name here, add its per-type keys to the field schema
# (e.g. a oneOf on answer_type) and teach analyze.py how to ask for and read it. Only score5 exists today.
ANSWER_TYPES = ["score5"]

_id = {"type": "string", "pattern": "^[a-z][a-z0-9_]{1,40}$"}
_text = {"type": "string", "minLength": 1}

FIELD_SCHEMA = {
    "type": "object",
    "properties": {
        "id": _id,
        "name": {"type": "string", "minLength": 1, "maxLength": 80},
        "definition": {
            **_text,
            "description": "What is judged, phrased so that 100 means the guideline's desired condition.",
        },
        "guideline_quote": {**_text, "description": "Guideline text this field comes from."},
        "weight": {"enum": WEIGHTS},
        "must_pass": {"type": "boolean"},
        "answer_type": {"enum": ANSWER_TYPES},
        "anchors": {
            "type": "object",
            "properties": {score: _text for score in SCORES},
            "required": SCORES,
            "additionalProperties": False,
        },
    },
    "required": [
        "id",
        "name",
        "definition",
        "guideline_quote",
        "weight",
        "must_pass",
        "answer_type",
        "anchors",
    ],
    "additionalProperties": False,
}

MOOD_AXIS_SCHEMA = {
    "type": "object",
    "properties": {
        "id": _id,
        "positive_word": {"type": "string", "minLength": 1, "maxLength": 40},
        "opposite_word": {"type": "string", "minLength": 1, "maxLength": 40},
        "guideline_quote": _text,
    },
    "required": ["id", "positive_word", "opposite_word", "guideline_quote"],
    "additionalProperties": False,
}

NOT_COMPILED_SCHEMA = {
    "type": "object",
    "properties": {"guideline_quote": _text, "reason": _text},
    "required": ["guideline_quote", "reason"],
    "additionalProperties": False,
}

# Fixed block present in every card. It is not derived from the guideline and cannot be removed or edited: the card
# must carry exactly this constant, and analyze.py fills it with its own call using SUMMARY_SCHEMA.
PHOTO_SUMMARY = {
    "id": "photo_summary",
    "version": 1,
    "locked": True,
    "parts": [
        "content_description",
        "vibe_and_mood",
        "sentiment",
        "mood_words",
        "response_to_user (only when the user gave context or instructions)",
    ],
}
SENTIMENT_LABELS = ["positive", "neutral", "negative", "mixed"]
SUMMARY_SCHEMA = {  # content comes first so the description is written before the mood and sentiment parts
    "type": "object",
    "properties": {
        "content_description": {"type": "string", "minLength": 1, "maxLength": 700},
        "vibe_and_mood": {"type": "string", "minLength": 1, "maxLength": 450},
        "sentiment": {
            "type": "object",
            "properties": {
                "label": {"enum": SENTIMENT_LABELS},
                "analysis": {"type": "string", "minLength": 1, "maxLength": 350},
            },
            "required": ["label", "analysis"],
            "additionalProperties": False,
        },
        "mood_words": {
            "type": "array",
            "items": {"type": "string", "minLength": 1, "maxLength": 30},
            "minItems": 3,
            "maxItems": 5,
        },
    },
    "required": ["content_description", "vibe_and_mood", "sentiment", "mood_words"],
    "additionalProperties": False,
}


def summary_schema(with_response: bool) -> dict:
    """SUMMARY_SCHEMA, plus a final response_to_user text when the user supplied context or instructions."""
    if not with_response:
        return SUMMARY_SCHEMA
    return {
        **SUMMARY_SCHEMA,
        "properties": {
            **SUMMARY_SCHEMA["properties"],
            "response_to_user": {"type": "string", "minLength": 1, "maxLength": 700},
        },
        "required": SUMMARY_SCHEMA["required"] + ["response_to_user"],
    }


# What the compiler model must produce. Code adds card_version and guideline_hash, never the model.
COMPILE_SCHEMA = {
    "type": "object",
    "properties": {
        "fields": {"type": "array", "items": FIELD_SCHEMA, "minItems": 1, "maxItems": 40},
        "mood_axes": {"type": "array", "items": MOOD_AXIS_SCHEMA, "maxItems": 12},
        "not_compiled": {"type": "array", "items": NOT_COMPILED_SCHEMA, "maxItems": 20},
    },
    "required": ["fields", "mood_axes", "not_compiled"],
    "additionalProperties": False,
}

# The stored, approved card: the compile output plus provenance written by code.
CARD_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "Answer card meta-schema",
    "type": "object",
    "properties": {
        "card_version": {"const": CARD_VERSION},
        "guideline_hash": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        "photo_summary": {"const": PHOTO_SUMMARY},
        **COMPILE_SCHEMA["properties"],
    },
    "required": [
        "card_version",
        "guideline_hash",
        "photo_summary",
        "fields",
        "mood_axes",
        "not_compiled",
    ],
    "additionalProperties": False,
}

_validator = Draft202012Validator(CARD_SCHEMA)

_manual_text = {"type": "string", "pattern": r"\S"}
_manual_properties = {
    "id": {**_id, "pattern": _id["pattern"].removesuffix("$") + r"\Z"},
    "name": _manual_text,
    "applies_to": _manual_text,
    "look_for": {
        "type": "array",
        "minItems": 1,
        "items": {**_manual_text, "pattern": r"^[^\r\n]*\S[^\r\n]*\Z"},
    },
}
_manual_validator = Draft202012Validator(
    {
        "type": "object",
        "properties": {
            "card_version": {"const": MANUAL_CARD_VERSION},
            "fields": {
                "type": "array",
                "minItems": 1,
                "items": {
                    "type": "object",
                    "properties": _manual_properties,
                    "required": list(_manual_properties),
                    "additionalProperties": False,
                },
            },
        },
        "required": ["card_version", "fields"],
        "additionalProperties": False,
    }
)


def is_manual_card(card) -> bool:
    return isinstance(card, dict) and card.get("card_version") == MANUAL_CARD_VERSION


def _normalize_field(f):
    """Current field shape. Old cards used importance and five named levels; applies_to was retired earlier."""
    if not isinstance(f, dict):
        return f
    out = {k: v for k, v in f.items() if k not in ("applies_to", "importance", "levels")}
    if "importance" in f and "weight" not in f:
        out["weight"] = _OLD_WEIGHT.get(f["importance"], f["importance"])
    if isinstance(f.get("levels"), dict) and "anchors" not in f:
        old = {_OLD_LEVEL[k]: v for k, v in f["levels"].items() if k in _OLD_LEVEL}
        out["anchors"] = {score: old[score] for score in SCORES if score in old}
    if out.get("answer_type") == "level5":
        out["answer_type"] = "score5"
    return out


def normalize_card(card):
    """Bring generated cards to the current generated shape, preserving hand-made cards."""
    if not isinstance(card, dict) or is_manual_card(card):
        return card
    out = {k: v for k, v in card.items() if k not in ("photo_summary", "card_version")}
    out["card_version"] = CARD_VERSION
    if isinstance(card.get("fields"), list):
        out["fields"] = [_normalize_field(f) for f in card["fields"]]
    ordered = {}
    for key in ("card_version", "guideline_hash"):
        if key in out:
            ordered[key] = out.pop(key)
    ordered["photo_summary"] = dict(PHOTO_SUMMARY)
    ordered.update(out)
    return ordered


def normalize_markdown(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n").strip() + "\n"


def guideline_hash(markdown: str) -> str:
    return hashlib.sha256(normalize_markdown(markdown).encode()).hexdigest()


def _squash(text: str) -> str:
    return (
        re.sub(r"\s+", " ", text.replace("’", "'").replace("“", '"').replace("”", '"'))
        .strip()
        .lower()
    )


def validate_card(card, markdown: str | None = None) -> list[str]:
    """Return a list of human-readable problems; empty means the card satisfies the contract.

    With `markdown`, the card must also have been generated from exactly that guideline text.
    """
    if not isinstance(card, dict):
        return ["card is missing or not a JSON object"]
    manual = is_manual_card(card)
    validator = _manual_validator if manual else _validator
    problems = [
        f"{'/'.join(map(str, e.absolute_path)) or 'card'}: {e.message[:200]}"
        for e in sorted(validator.iter_errors(card), key=lambda e: list(e.absolute_path))
    ]
    if problems:
        return problems
    for kind in ("fields",) if manual else ("fields", "mood_axes"):
        seen = set()
        dupes = set()
        for item in card[kind]:
            if item["id"] in seen:
                dupes.add(item["id"])
            seen.add(item["id"])
        if dupes:
            problems.append(f"duplicate ids in {kind}: {', '.join(sorted(dupes))}")
    if not manual and markdown is not None and card["guideline_hash"] != guideline_hash(markdown):
        problems.append(
            "card was generated from different guideline text than the one being saved "
            "(guideline_hash mismatch); regenerate the card"
        )
    return problems


def quote_warnings(card: dict, markdown: str) -> list[str]:
    """Non-blocking: quotes the compiler wrote that do not appear verbatim in the guideline."""
    text = _squash(markdown)
    out = []
    for kind in ("fields", "mood_axes", "not_compiled"):
        for item in card.get(kind, []):
            if _squash(item["guideline_quote"]) not in text:
                out.append(
                    f"{kind}/{item.get('id') or item['guideline_quote'][:30]}: quote not found verbatim in guideline"
                )
    return out
