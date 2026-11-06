import logging

from celery import shared_task

from modules.guidelines import answer_cards, compiler
from modules.guidelines.answer_cards import Status
from shared.model_cap import CallOrigin
from shared.vision import ModelBudgetExceeded, ModelBusy, ModelUnavailable, QwenAdapter

logger = logging.getLogger(__name__)

# Safe, fixed messages. Model output and guideline text never reach an error message.
ERRORS = {
    "too_long": "This guideline is too long for the model. Shorten it and try again.",
    "model_busy": "The model is busy with other requests. Please try again in a moment.",
    "model_unavailable": "The model could not be reached. Please try again.",
    "invalid_card": "The model did not produce a valid answer card. Please try again.",
    "internal": "Something went wrong while generating the card. Please try again.",
}


def _fail(generation_id, code, **extra):
    answer_cards.finish(
        generation_id,
        status=Status.FAILED,
        error={"code": code, "message": ERRORS[code], **extra},
    )
    logger.warning(
        "Answer card generation failed",
        extra={"generation_id": generation_id, "failure": code},
    )


@shared_task(name="guidelines.compile_answer_card")
def compile_answer_card(generation_id: str) -> str | None:
    """Compile one guideline into an answer card. The payload is only an ID."""
    record = answer_cards.load(generation_id)
    if record is None or record["status"] != Status.RUNNING:
        # Expired, or a duplicate delivery of a generation that already finished.
        return record["status"] if record else None
    try:
        result = compiler.compile_card(record["markdown"], QwenAdapter(CallOrigin.CARD_GENERATION))
    except compiler.CompileFailed as exc:
        # The problems name schema paths and ids, never model prose, so the admin may see them.
        _fail(generation_id, "invalid_card", problems=exc.problems[:20])
    except (ModelBudgetExceeded, ValueError):
        _fail(generation_id, "too_long")
    except ModelBusy:
        _fail(generation_id, "model_busy")
    except ModelUnavailable:
        _fail(generation_id, "model_unavailable")
    except Exception:
        logger.exception("Answer card generation crashed", extra={"generation_id": generation_id})
        _fail(generation_id, "internal")
    else:
        answer_cards.finish(generation_id, status=Status.SUCCEEDED, **result)
        logger.info(
            "Answer card generated",
            extra={
                "generation_id": generation_id,
                "attempts": result["attempts"],
                "criteria": len(result["card"]["fields"]),
            },
        )
    latest = answer_cards.load(generation_id)
    return latest["status"] if latest else None
