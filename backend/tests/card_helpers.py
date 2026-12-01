"""A valid answer card, so tests can save guidelines (a card is required)."""

import copy

from modules.guidelines import cards

KIND = "lifestyle photos of people"
SAMPLE_CARD = {
    "card_version": cards.CARD_VERSION,
    "rules": [
        {
            "id": "bright_natural_light",
            "name": "Bright, natural light",
            "applies_to": None,
            "meets": ["The scene is bright and evenly lit, like daylight."],
            "misses": ["Shadows across faces are dark and hard-edged."],
            "mixed": ["The light is mostly natural, but a small area has hard shadows."],
            "not_a_fault": ["Soft, gradual shadows that give faces shape are fine."],
        },
        {
            "id": "real_unposed_moments",
            "name": "Real, unposed moments",
            "applies_to": KIND,
            "meets": ["People are caught in the middle of a real activity."],
            "misses": [
                "People have stopped what they are doing to pose for the camera.",
                "Someone staring at a phone screen is the main action of the photo.",
            ],
            "mixed": [],
            "not_a_fault": [],
        },
        {
            "id": "no_illustration_on_the_photo",
            "name": "No illustration on the photo",
            "applies_to": None,
            "meets": ["The photo has no drawn illustration on it."],
            "misses": ["Drawn shapes or icons sit on top of the photo."],
            "mixed": [],
            "not_a_fault": [],
        },
    ],
}
RULE_IDS = [r["id"] for r in SAMPLE_CARD["rules"]]


def card_for(markdown: str = "") -> dict:
    """The sample card. Cards no longer depend on the guideline text, so `markdown` is unused."""
    return copy.deepcopy(SAMPLE_CARD)


def adapter_factory(adapter):
    """A stand-in for `QwenAdapter(origin)` that hands out `adapter` and records the origin."""

    def build(origin):
        adapter.origin = origin
        return adapter

    return build
