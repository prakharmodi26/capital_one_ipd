"""The answer card: the brand's photo rules in one versioned shape, and its validation.

A card (`card-meta-4`) is an ordered list of rules. Each rule has a hidden id, a name, the
kind of photo it applies to (null for every photo) and its lines: what meets it and what
misses it (one or more each), and optionally what is mixed and what is not a fault. It is
the same shape as the suggested guideline Markdown (`## Rule name`, `Applies to:`, and
`- Meets:` / `- Misses:` / `- Mixed:` / `- Not a fault:` bullets).

Older cards (`card-meta-2`, generated with scores and weights, and `card-meta-3`, hand-made
with "what to look for" lines) stay stored and readable on their guideline versions, but
cannot be used for new analyses.
"""

from __future__ import annotations

import re
import unicodedata

from jsonschema import Draft202012Validator

CARD_VERSION = "card-meta-4"
OLDER_CARD_VERSIONS = ("card-meta-2", "card-meta-3")
LEVELS = ["meets", "mixed", "misses"]
# What a model may answer for one rule: a level, or one of the two non-level answers.
ANSWERS = LEVELS + ["cannot_assess", "not_applicable"]
# The lines of one rule, in the order the guideline writes and the model reads them.
LINE_KINDS = {"meets": "Meets", "misses": "Misses", "mixed": "Mixed", "not_a_fault": "Not a fault"}
REQUIRED_LINES = ("meets", "misses")
EVERY_PHOTO = "every photo"
NAME_MAX = 80

_ID_PATTERN = r"^[a-z][a-z0-9_]{1,40}\Z"
_line = {"type": "string", "pattern": r"^[^\r\n]*\S[^\r\n]*\Z", "maxLength": 1000}
RULE_PROPERTIES = {
    "id": {"type": "string", "pattern": _ID_PATTERN},
    "name": {**_line, "maxLength": NAME_MAX},
    "applies_to": {"anyOf": [{"type": "null"}, {**_line, "maxLength": 300}]},
    **{
        kind: {"type": "array", "minItems": 1 if kind in REQUIRED_LINES else 0, "items": _line}
        for kind in LINE_KINDS
    },
}
CARD_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "Answer card (card-meta-4)",
    "type": "object",
    "properties": {
        "card_version": {"const": CARD_VERSION},
        "rules": {
            "type": "array",
            "minItems": 1,
            "maxItems": 60,
            "items": {
                "type": "object",
                "properties": RULE_PROPERTIES,
                "required": list(RULE_PROPERTIES),
                "additionalProperties": False,
            },
        },
    },
    "required": ["card_version", "rules"],
    "additionalProperties": False,
}
_validator = Draft202012Validator(CARD_SCHEMA)


def is_current(card) -> bool:
    return isinstance(card, dict) and card.get("card_version") == CARD_VERSION


def applies_to(text: str | None) -> str | None:
    """The stored applicability: trimmed text, or None for every photo."""
    text = (text or "").strip()
    return None if text.rstrip(".").casefold() in ("", EVERY_PHOTO) else text


def normalize_card(card):
    """A current card with "every photo" stored as null. Anything else is returned as is."""
    if not is_current(card) or not isinstance(card.get("rules"), list):
        return card
    return {
        **card,
        "rules": [
            {**rule, "applies_to": applies_to(rule.get("applies_to"))}
            if isinstance(rule, dict) and isinstance(rule.get("applies_to"), str)
            else rule
            for rule in card["rules"]
        ],
    }


def validate_card(card) -> list[str]:
    """Human-readable problems; empty means the card can be saved and used."""
    if not isinstance(card, dict):
        return ["card is missing or not a JSON object"]
    if card.get("card_version") in OLDER_CARD_VERSIONS:
        return [f"{card['card_version']} is an older card format; save the rules as {CARD_VERSION}"]
    problems = [
        f"{'/'.join(map(str, e.absolute_path)) or 'card'}: {e.message[:200]}"
        for e in sorted(_validator.iter_errors(card), key=lambda e: list(e.absolute_path))
    ]
    if problems:
        return problems
    ids = [rule["id"] for rule in card["rules"]]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        problems.append(f"duplicate rule ids: {', '.join(dupes)}")
    return problems


def rule_id(name: str, used: set[str]) -> str:
    """A hidden id made from a rule's name, unique among `used` (which it joins).

    Same steps as the editor (frontend/src/manualCard.js), so a rule gets the same id
    whichever side names it.
    """
    plain = unicodedata.normalize("NFKD", name)
    plain = "".join(c for c in plain if not unicodedata.combining(c)).lower()
    slug = re.sub(r"[^a-z0-9]+", "_", plain).strip("_")
    base = (
        slug if re.match(r"[a-z]", slug) and len(slug) > 1 else f"rule_{slug}" if slug else "rule"
    )
    candidate, index = base[:41], 2
    while candidate in used:
        suffix = f"_{index}"
        candidate, index = base[: 41 - len(suffix)] + suffix, index + 1
    used.add(candidate)
    return candidate
