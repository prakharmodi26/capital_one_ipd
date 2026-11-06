"""A valid answer card for any guideline text, so tests can save guidelines (a card is required)."""

import copy
import json
from pathlib import Path

from modules.guidelines import cards

SAMPLE_CARD = json.loads(
    (Path(__file__).parent / "fixtures" / "answer-card-v3.json").read_text(encoding="utf-8")
)


def card_for(markdown: str) -> dict:
    """The v3 sample card, stamped as generated from `markdown`."""
    card = copy.deepcopy(SAMPLE_CARD)
    card["guideline_hash"] = cards.guideline_hash(markdown)
    return card


def adapter_factory(adapter):
    """A stand-in for `QwenAdapter(origin)` that hands out `adapter` and records the origin."""

    def build(origin=None):
        adapter.origin = origin
        return adapter

    return build
