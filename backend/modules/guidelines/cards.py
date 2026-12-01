"""The answer card (card-meta-4 rules) as the guideline module uses it.

The card format and its validation live in `brandcheck.scorer`, the plain-Python scorer the
app shares with the brandcheck package; this module only names them for the guideline code.
"""

from brandcheck.scorer import (  # noqa: F401 - re-exported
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
