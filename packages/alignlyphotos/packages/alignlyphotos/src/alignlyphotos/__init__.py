"""alignlyPhotos: check brand photos against rules written in code, with any vision model.

from alignlyphotos import Card, Rule, OpenAICompatibleModel, check_photo

card = Card(name="My brand", rules=[Rule(name="Bright, natural light", meets=[...], misses=[...])])
model = OpenAICompatibleModel.from_env()
result = check_photo("photo.jpg", card, model)
for r in result.rules:
    print(r.name, r.level, r.justification)

The building blocks (request builders, the picture-kind check, the reply reader) are in
`alignlyphotos.scorer`, the same module the Alignly app scores with.
"""

from alignlyphotos import scorer
from alignlyphotos.adapters import AnthropicModel, model_from_env
from alignlyphotos.batch import check_many, find_photos, write_csv
from alignlyphotos.card import Card, InvalidCard, Rule, card_from_markdown, load_card, read_markdown
from alignlyphotos.check import CallInfo, PhotoResult, RuleResult, check_photo
from alignlyphotos.evaluate import evaluate, read_labels
from alignlyphotos.model import (
    ModelBudgetExceeded,
    ModelReply,
    ModelUnavailable,
    OpenAICompatibleModel,
    VisionModel,
)
from alignlyphotos.report import write_html
from alignlyphotos.scorer import AnswerCutOff, AnswerFailed

__version__ = "0.3.1"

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
    "card_from_markdown",
    "check_many",
    "check_photo",
    "evaluate",
    "find_photos",
    "load_card",
    "model_from_env",
    "read_labels",
    "read_markdown",
    "scorer",
    "write_csv",
    "write_html",
]
