"""Judge one photo against the rules of a saved answer card, with the app's settings and model.

The scorer itself (prompts, requests, reply checks, answers) is `brandcheck.scorer`, the
brandcheck package's plain-Python scorer, so the app and the package behave the same. This
module feeds it the app's settings and sends its requests through the app's vision adapter.
"""

from brandcheck import scorer as rule_scorer
from brandcheck.scorer import (  # noqa: F401 - re-exported for the pipeline and tests
    INSTRUCTION,
    KINDS,
    PROMPT_VERSION,
    SYSTEM,
    AnswerCutOff,
    AnswerFailed,
    CallRequest,
    answers_from,
)
from django.conf import settings

from shared.vision import ModelReply, VisionAdapter


def options() -> dict:
    """The scorer options the app's settings decide."""
    return {
        "rules_per_call": settings.ANALYSIS_RULES_PER_CALL,
        "max_output_tokens": settings.VISION_MODEL_MAX_OUTPUT_TOKENS,
        "logprobs": settings.VISION_MODEL_REQUEST_LOGPROBS,
    }


def requests_for(card: dict, image_url: str, *, user_context="") -> list[CallRequest]:
    return rule_scorer.requests_for(card, image_url, user_context=user_context, **options())


def send(request: CallRequest, adapter: VisionAdapter, **adapter_options) -> ModelReply:
    return adapter.complete(
        request.messages,
        request.schema,
        name=request.schema_name,
        max_tokens=request.max_tokens,
        logprobs=request.logprobs,
        **adapter_options,
    )


def read_reply(request: CallRequest, reply: ModelReply) -> dict:
    return rule_scorer.read_reply(request, reply.content, reply.finish_reason)


def score_photo(card: dict, image_url: str, adapter: VisionAdapter, **adapter_options):
    """Every call of one photo at once, for the guideline test. Returns (answers, replies)."""
    return rule_scorer.score_photo(
        card, image_url, lambda request: send(request, adapter, **adapter_options), **options()
    )
