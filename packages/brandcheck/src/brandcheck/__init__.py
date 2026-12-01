"""brandcheck: check brand photos against rules written in code, with any vision model.

from brandcheck import Card, Rule, OpenAICompatibleModel, check_photo

card = Card(name="My brand", rules=[Rule(name="Bright, natural light", meets=[...], misses=[...])])
model = OpenAICompatibleModel.from_env()
result = check_photo("photo.jpg", card, model)
for r in result.rules:
    print(r.name, r.level, r.justification)

The building blocks (request builders, the picture-kind check, the reply reader) are in
`brandcheck.scorer`, the same module the Alignly app scores with.
"""

from brandcheck import scorer
from brandcheck.adapters import AnthropicModel, model_from_env
from brandcheck.batch import check_many, find_photos, write_csv
from brandcheck.card import Card, InvalidCard, Rule, load_card
from brandcheck.check import CallInfo, PhotoResult, RuleResult, check_photo
from brandcheck.evaluate import evaluate, read_labels
from brandcheck.model import (
    ModelBudgetExceeded,
    ModelReply,
    ModelUnavailable,
    OpenAICompatibleModel,
    VisionModel,
)
from brandcheck.report import write_html
from brandcheck.scorer import AnswerCutOff, AnswerFailed

__version__ = "0.3.0"

__all__ = [
    "AnswerCutOff",
    "AnswerFailed",
    "AnthropicModel",
    "CallInfo",
    "Card",
    "InvalidCard",
    "ModelBudgetExceeded",
    "ModelReply",
    "ModelUnavailable",
    "OpenAICompatibleModel",
    "PhotoResult",
    "Rule",
    "RuleResult",
    "VisionModel",
    "check_many",
    "check_photo",
    "evaluate",
    "find_photos",
    "load_card",
    "model_from_env",
    "read_labels",
    "scorer",
    "write_csv",
    "write_html",
]
