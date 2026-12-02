"""The answer card (card-meta-4 rules) as the guideline module uses it.

The card format and its validation live in `alignlyphotos.scorer`, the plain-Python scorer the
app shares with the alignlyphotos package; this module only names them for the guideline code.
"""

from alignlyphotos.scorer import (  # noqa: F401 - re-exported
    ANSWERS,
    CARD_VERSION,
    EVERY_PHOTO,
    LEVELS,
    LINE_KINDS,
    NAME_MAX,
    OLDER_CARD_VERSIONS,
    REQUIRED_LINES,
    applies_to,
    is_current,
    normalize_card,
    rule_id,
    validate_card,
)

# The photo summary: a display-only description of every photo, filled by its own call. It is
# not part of the card, and nothing reads it to judge a rule.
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
