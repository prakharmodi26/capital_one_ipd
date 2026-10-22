"""Stateless previews: no ORM, storage, queue, cache or session writes."""

import base64
import hashlib
import io
import json
import warnings
from pathlib import Path
from typing import Literal

from django.core import signing
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import ValidationError as SchemaError
from rest_framework.exceptions import UnsupportedMediaType, ValidationError

from modules.analysis import provisional_test_contract as contract
from shared.api.exceptions import ModelServiceError, PayloadTooLarge
from shared.vision import ModelUnavailable, VisionAdapter

MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
SALT = "guideline-test-v0"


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
        ".jpg": ("JPEG", "image/jpeg"),
        ".jpeg": ("JPEG", "image/jpeg"),
        ".png": ("PNG", "image/png"),
    }.get(extension)
    if expected is None or upload.content_type != expected[1]:
        raise UnsupportedMediaType(upload.content_type)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as image:
                if image.format != expected[0] or image.width * image.height > MAX_IMAGE_PIXELS:
                    raise ValueError
                if image.width < 1 or image.height < 1:
                    raise ValueError
                image.verify()
            with Image.open(io.BytesIO(raw)) as image:
                image.load()
                normalized = ImageOps.exif_transpose(image).convert("RGB")
                normalized.thumbnail((2048, 2048))
                output = io.BytesIO()
                normalized.save(output, format="JPEG")
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ):
        raise UnsupportedMediaType(
            upload.content_type, "Choose a valid JPEG or PNG image."
        ) from None
    url = "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode("ascii")
    return url, hashlib.sha256(raw).hexdigest()


def validate_markdown(markdown):
    if not isinstance(markdown, str) or not markdown.strip() or len(markdown) > 100_000:
        raise ValidationError({"markdown": "Supply 1 to 100,000 characters of Markdown."})
    return markdown


def complete(adapter: VisionAdapter, messages, schema):
    for attempt in range(3):
        try:
            reply = adapter.complete(messages, schema.model_json_schema())
        except ModelUnavailable:
            raise ModelServiceError() from None
        try:
            return schema.model_validate_json(reply.content), reply
        except SchemaError:
            if attempt == 2:
                raise ModelServiceError() from None
            messages = [
                *messages,
                {
                    "role": "user",
                    "content": contract.REPAIR,
                },
            ]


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


def analyze(*, actor, markdown, upload, adapter: VisionAdapter):
    markdown = validate_markdown(markdown)
    image_url, image_hash = normalize_image(upload)
    messages = context_messages(markdown, image_url, contract.ANALYZE)
    result, reply = complete(adapter, messages, contract.TestAnalysis)
    analysis = {
        "result": result.model_dump(),
        "computed_verdict": contract.preview_verdict(result),
        "provenance": {
            "guideline": "Unsaved candidate",
            "guideline_hash": hashlib.sha256(markdown.encode()).hexdigest(),
            "prompt_version": contract.VERSION,
            "schema_version": contract.VERSION,
            "policy_version": contract.VERSION,
            "prompt_hash": hashlib.sha256(json.dumps(messages).encode()).hexdigest(),
            "requested_model": reply.requested_model,
            "returned_model": reply.returned_model,
        },
    }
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
