"""brandcheck: score brand photos against a guideline, with any vision model.

    from brandcheck import OpenAICompatibleModel, make_card, check_photo

    model = OpenAICompatibleModel.from_env()
    card = make_card(open("guideline.md").read(), model)["card"]
    result = check_photo("photo.jpg", card, model)
    print(result["brand_score"]["score"])
"""

from brandcheck.check import InvalidCard, check_photo, load_card, make_card
from brandcheck.compiler import CompileFailed
from brandcheck.model import (
    ModelBudgetExceeded,
    ModelReply,
    ModelUnavailable,
    OpenAICompatibleModel,
    VisionModel,
)
from brandcheck.score import brand_score

__version__ = "0.1.0"

__all__ = [
    "CompileFailed",
    "InvalidCard",
    "ModelBudgetExceeded",
    "ModelReply",
    "ModelUnavailable",
    "OpenAICompatibleModel",
    "VisionModel",
    "brand_score",
    "check_photo",
    "load_card",
    "make_card",
]