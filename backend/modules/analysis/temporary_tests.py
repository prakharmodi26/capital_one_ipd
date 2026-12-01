"""Stateless previews: no ORM, storage, queue, cache or session writes."""

import hashlib
import io
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

from django.core import signing
from PIL import Image, UnidentifiedImageError
from pydantic import ValidationError as SchemaError
from rest_framework.exceptions import UnsupportedMediaType, ValidationError

from modules.analysis import card_analysis
from modules.analysis import provisional_test_contract as contract
from modules.guidelines import cards
from modules.guidelines import services as guidelines
from shared import image_prep
from shared.api.exceptions import (
    Conflict,
    InvalidAnswerCard,
    ModelBudgetError,
    ModelBusyError,
    ModelServiceError,
    PayloadTooLarge,
)
from shared.vision import ModelBudgetExceeded, ModelBusy, ModelUnavailable, VisionAdapter

MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
SALT = "guideline-test-v0"

logger = logging.getLogger(__name__)


class Message(contract.Contract):
    role: Literal["user", "assistant"]
    content: contract.Text


def normalize_image(upload) -> tuple[str, str]:
    if upload.size > MAX_IMAGE_BYTES:
        raise PayloadTooLarge()
    raw = upload.read(MAX_IMAGE_BYTES + 1)
    if len(raw) > MAX_IMAGE_BYTES:
        raise PayloadTooLarge()
    extension = Path(upload.name).suffix.lower()
    expected = {
        ".jpg": ({"JPEG", "MPO"}, "image/jpeg"),
        ".jpeg": ({"JPEG", "MPO"}, "image/jpeg"),
        ".png": ({"PNG"}, "image/png"),
    }.get(extension)
    if expected is None or upload.content_type != expected[1]:
        raise UnsupportedMediaType(upload.content_type)
    try:
        with Image.open(io.BytesIO(raw)) as image:
            if image.format not in expected[0] or image.width * image.height > MAX_IMAGE_PIXELS:
                raise ValueError
            if image.width < 1 or image.height < 1:
                raise ValueError
            image.verify()
        # The same preparation the analysis worker uses, so both see the same pixels.
        url = image_prep.prepare(raw).data_url()
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        SyntaxError,
        Image.DecompressionBombError,
        image_prep.ImageRejected,
    ):
        raise UnsupportedMediaType(
            upload.content_type, "Choose a valid JPEG or PNG image."
        ) from None
    return url, hashlib.sha256(raw).hexdigest()


def complete(adapter: VisionAdapter, messages, schema):
    try:
        reply = adapter.complete(messages, schema.model_json_schema())
    except ModelBudgetExceeded:
        raise ModelBudgetError() from None
    except ModelBusy:
        raise ModelBusyError() from None
    except ModelUnavailable:
        raise ModelServiceError() from None
    try:
        return schema.model_validate_json(reply.content), reply
    except SchemaError as exc:
        logger.warning(
            "Model call failed",
            extra={"model_failure": "invalid_schema", "error_count": exc.error_count()},
        )
        raise ModelServiceError() from None


def context_messages(markdown, image_url, instruction):
    return [
        {"role": "system", "content": contract.SYSTEM},
        {
            "role": "user",
            "content": [
                {
                    "type": "text",
                    "text": json.dumps({"candidate_guideline": markdown, "task": instruction}),
                },
                {"type": "image_url", "image_url": {"url": image_url}},
            ],
        },
    ]


def resolve_card(markdown, answer_card):
    """The card to test with, and where it came from. 409 NO_ANSWER_CARD when there is none.

    A card sent with the request wins; it is named after the saved version it equals (same
    text and same rules), or "Unsaved candidate". Otherwise the newest saved version with
    exactly this text and a current card is used. The view calls this, because it reads the
    database (reads only, nothing is written).
    """
    version = guidelines.version_with_card_for(markdown)
    if answer_card is not None:
        guidelines.require_current_card(answer_card)
        card = cards.normalize_card(answer_card)
        problems = cards.validate_card(card)
        if problems:
            raise InvalidAnswerCard({"answer_card": problems[:20]})
        saved = version is not None and version.answer_card == card
        return card, f"Version {version.sequence}" if saved else "Unsaved candidate"
    if version is None:
        raise Conflict(
            "NO_ANSWER_CARD", "This guideline text has no answer card. Add its rules first."
        )
    return version.answer_card, f"Version {version.sequence}"


def _summary(image_url, adapter):
    try:
        return card_analysis.summarize_photo(image_url, adapter)
    except (ModelBudgetExceeded, ModelUnavailable, card_analysis.AnswerFailed):
        return None  # the rule answers still stand without the summary


def card_preview(card, source, image_url, adapter):
    # The summary call goes out with the rule calls; if it fails the test shows no summary.
    with ThreadPoolExecutor(max_workers=1) as pool:
        summary = pool.submit(_summary, image_url, adapter)
        try:
            answers, replies = card_analysis.score_photo(card, image_url, adapter)
        except ModelBudgetExceeded:
            raise ModelBudgetError() from None
        except ModelBusy:
            raise ModelBusyError() from None
        except ModelUnavailable:
            raise ModelServiceError() from None
        except card_analysis.AnswerFailed as exc:
            logger.warning("Model call failed", extra={"model_failure": "invalid_rule_answer"})
            raise ModelServiceError() from exc
    return {
        "result": {"mode": "answer_card", "photo_summary": summary.result(), "answers": answers},
        "provenance": {
            "guideline": source,
            "prompt_version": card_analysis.PROMPT_VERSION,
            "schema_version": card["card_version"],
            "requested_model": replies[0].requested_model,
            "returned_model": replies[0].returned_model,
        },
    }


def analyze(*, actor, markdown, upload, adapter: VisionAdapter, card, card_source):
    image_url, image_hash = normalize_image(upload)
    analysis = card_preview(card, card_source, image_url, adapter)
    # The editor holds this signed context; the server retains no test resource.
    context = signing.dumps(
        {"actor": str(actor), "image_hash": image_hash, "markdown": markdown, "analysis": analysis},
        salt=SALT,
    )
    return {"analysis": analysis, "context": context}


def chat(*, actor, context, upload, messages_json, adapter: VisionAdapter):
    try:
        pinned = signing.loads(context, salt=SALT)
        if pinned["actor"] != str(actor):
            raise signing.BadSignature()
    except (signing.BadSignature, TypeError, ValueError):
        raise ValidationError({"context": "Run a new temporary analysis first."}) from None
    try:
        raw = json.loads(messages_json)
        if not isinstance(raw, list) or not 1 <= len(raw) <= 21 or len(raw) % 2 != 1:
            raise ValueError
        messages = [Message.model_validate(item) for item in raw]
        if any(m.role != ("user" if i % 2 == 0 else "assistant") for i, m in enumerate(messages)):
            raise ValueError
    except (SchemaError, ValueError, TypeError):
        raise ValidationError(
            {"messages": "Supply up to 10 prior turns and one new message."}
        ) from None
    image_url, image_hash = normalize_image(upload)
    if image_hash != pinned["image_hash"]:
        raise ValidationError({"file": "Use the image from this temporary analysis."})
    model_messages = context_messages(pinned["markdown"], image_url, contract.CHAT)
    model_messages.append({"role": "user", "content": json.dumps(pinned["analysis"])})
    model_messages.extend(m.model_dump() for m in messages)
    answer, _reply = complete(adapter, model_messages, contract.TestAnswer)
    return {"answer": answer.answer}
