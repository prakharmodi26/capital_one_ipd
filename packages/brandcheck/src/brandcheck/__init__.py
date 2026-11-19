"""brandcheck: score brand photos against a guideline, with any vision model.

from brandcheck import OpenAICompatibleModel, make_card, check_photo

model = OpenAICompatibleModel.from_env()
card = make_card(open("guideline.md").read(), model)["card"]
result = check_photo("photo.jpg", card, model)
print(result["brand_score"]["score"])
"""

from brandcheck.adapters import AnthropicModel, model_from_env
from brandcheck.batch import check_many, find_photos, write_csv
from brandcheck.card_tools import card_table, edit_card
from brandcheck.check import InvalidCard, check_photo, load_card, make_card
from brandcheck.compiler import CompileFailed
from brandcheck.evaluate import evaluate, read_labels
from brandcheck.model import (
    ModelBudgetExceeded,
    ModelReply,
    ModelUnavailable,
    OpenAICompatibleModel,
    VisionModel,
)
from brandcheck.report import write_html
from brandcheck.score import brand_score

__version__ = "0.2.0"

__all__ = [
    "AnthropicModel",
    "CompileFailed",
    "InvalidCard",
    "ModelBudgetExceeded",
    "ModelReply",
    "ModelUnavailable",
    "OpenAICompatibleModel",
    "VisionModel",
    "brand_score",
    "card_table",
    "check_many",
    "check_photo",
    "edit_card",
    "evaluate",
    "find_photos",
    "load_card",
    "make_card",
    "model_from_env",
    "read_labels",
    "write_csv",
    "write_html",
]
