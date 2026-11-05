"""Shared test tools for the analysis pipeline: a fake model and a factory for queued runs."""

import io
import json
import threading
from collections import deque

from PIL import Image

from modules.accounts.models import User
from modules.analysis.models import AnalysisRun
from modules.guidelines.models import ActiveGuideline, GuidelineVersion
from modules.submissions.models import ImageBlob, Submission
from shared.storage import get_storage
from shared.vision import ModelReply
from tests.card_helpers import SAMPLE_CARD, card_for
from tests.test_guideline_answer_cards import FIELD_IDS, MOOD_IDS, SUMMARY, tokens_for

__all__ = [
    "FIELD_IDS",
    "MOOD_IDS",
    "SUMMARY",
    "FakeModel",
    "SAMPLE_CARD",
    "make_run",
    "png_bytes",
    "reply",
]

RESPONSE = "You asked about the light: it is bright and soft."


def png_bytes(size=(64, 48), color="white") -> bytes:
    output = io.BytesIO()
    Image.new("RGB", size, color).save(output, format="PNG")
    return output.getvalue()


def reply(content, *, finish_reason="stop", tokens=None, request_id="req-1") -> ModelReply:
    return ModelReply(
        content, "fake-model", "fake-model-returned", tokens, finish_reason, request_id
    )


class FakeModel:
    """A stand-in for the vision adapter. Safe to call from the pipeline's two threads.

    `card` and `summary` queue the next replies of that call. An item is an exception to
    raise, a ModelReply to return, or a callable that builds one. When the queue is empty
    the call gets a valid reply.
    """

    def __init__(self, scores=None):
        self.scores = scores or {i: "100" for i in FIELD_IDS}
        self.card = deque()
        self.summary = deque()
        self.calls = []
        self._lock = threading.Lock()

    def complete(self, messages, schema, **kwargs):
        with self._lock:
            self.calls.append({"messages": messages, "schema": schema, **kwargs})
            queue = self.card if kwargs["name"] == "full_card" else self.summary
            item = queue.popleft() if queue else None
        if callable(item) and not isinstance(item, Exception):
            item = item()
        if isinstance(item, Exception):
            raise item
        if item is not None:
            return item
        return self.valid_card() if kwargs["name"] == "full_card" else self.valid_summary(schema)

    def valid_card(self) -> ModelReply:
        text, tokens = tokens_for(self.scores)
        return reply(text, tokens=tokens, request_id="req-card")

    def valid_summary(self, schema=None) -> ModelReply:
        data = dict(SUMMARY)
        if schema and "response_to_user" in schema["properties"]:
            data["response_to_user"] = RESPONSE
        return reply(json.dumps(data), request_id="req-summary")

    def calls_named(self, name):
        return [c for c in self.calls if c["name"] == name]


def make_run(
    source=Submission.Source.LIVE,
    *,
    context="",
    card=True,
    store_image=True,
    markdown="# Photos\n- Use daylight.",
) -> AnalysisRun:
    """A queued run on a guideline with a card and a stored photo."""
    user = User.objects.filter(username="uploader").first() or User.objects.create_user(
        email="uploader@example.com", username="uploader", password="pw-12345-xyz", role="user"
    )
    version = GuidelineVersion.objects.filter(markdown=markdown).first()
    if version is None:
        version = GuidelineVersion.objects.create(
            sequence=(GuidelineVersion.objects.count() + 1),
            markdown=markdown,
            content_hash="h" * 64,
            contract_version="1",
            answer_card=card_for(markdown) if card else None,
            created_by=user,
        )
    ActiveGuideline.objects.get_or_create(pk=1, defaults={"guideline_version": version})
    data = png_bytes()
    key = f"originals/test/{len(ImageBlob.objects.all())}.png"
    if store_image:
        get_storage().put(key, data, "image/png")
    blob = ImageBlob.objects.create(
        sha256="a" * 64,
        original_key=key,
        mime_type="image/png",
        size_bytes=len(data),
        width=64,
        height=48,
    )
    submission = Submission.objects.create(
        source=source, image_blob=blob, original_filename="p.png", uploaded_by=user
    )
    return AnalysisRun.objects.create(
        submission=submission, guideline_version=version, context=context
    )
