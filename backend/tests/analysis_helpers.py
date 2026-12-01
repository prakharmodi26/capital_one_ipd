"""Shared test tools for the analysis pipeline: a fake model and a factory for queued runs."""

import io
import json
import threading
from collections import defaultdict, deque

from PIL import Image

from modules.accounts.models import User
from modules.analysis.models import AnalysisRun
from modules.guidelines.models import ActiveGuideline, GuidelineVersion
from modules.submissions.models import ImageBlob, Submission
from shared.storage import get_storage
from shared.vision import ModelReply
from tests.card_helpers import KIND, RULE_IDS, SAMPLE_CARD, card_for

__all__ = [
    "FIRST",
    "KIND",
    "KINDS",
    "RULE_IDS",
    "SAMPLE_CARD",
    "SECOND",
    "FakeModel",
    "make_run",
    "png_bytes",
    "reply",
]

KINDS = "kinds"
FIRST, SECOND = (f"rules:{i}" for i in RULE_IDS[:2])


def png_bytes(size=(64, 48), color="white") -> bytes:
    output = io.BytesIO()
    Image.new("RGB", size, color).save(output, format="PNG")
    return output.getvalue()


def reply(content, *, finish_reason="stop", tokens=None, request_id="req-1") -> ModelReply:
    return ModelReply(
        content, "fake-model", "fake-model-returned", tokens, finish_reason, request_id
    )


def call_key(schema, name) -> str:
    return KINDS if name == "picture_kinds" else "rules:" + ",".join(schema["properties"])


class FakeModel:
    """A stand-in for the vision adapter. Safe to call from the pipeline's threads.

    Each call key ("kinds", "rules:<ids>") has a queue of next replies. An item is an exception
    to raise, a ModelReply to return, or a callable that builds one. When a queue is empty the
    call gets a valid reply: `levels` per rule id (default meets) and `kinds` per kind (default
    yes). `card` is the first rule's queue and `other` the second's.
    """

    def __init__(self, levels=None, kinds=None):
        self.levels = levels or {}
        self.kinds = kinds or {}
        self.queues = defaultdict(deque)
        self.calls = []
        self._lock = threading.Lock()

    @property
    def card(self):
        return self.queues[FIRST]

    @property
    def other(self):
        return self.queues[SECOND]

    def complete(self, messages, schema, **kwargs):
        key = call_key(schema, kwargs["name"])
        with self._lock:
            self.calls.append({"messages": messages, "schema": schema, "key": key, **kwargs})
            queue = self.queues[key]
            item = queue.popleft() if queue else None
        if callable(item) and not isinstance(item, Exception):
            item = item()
        if isinstance(item, Exception):
            raise item
        if item is not None:
            return item
        return self.valid(key, schema)

    def valid(self, key, schema=None) -> ModelReply:
        if key == KINDS:
            kinds = list(schema["properties"]) if schema else [KIND]
            data = {k: self.kinds.get(k, "yes") for k in kinds}
        else:
            data = {
                i: {"justification": f"Seen for {i}.", "level": self.levels.get(i, "meets")}
                for i in key.removeprefix("rules:").split(",")
            }
        return reply(json.dumps(data), request_id=f"req-{key}")

    def fail_every_call(self, error, times=1):
        """Queue `error` as the next `times` replies of every call of the sample card."""
        for key in (KINDS, *(f"rules:{i}" for i in RULE_IDS)):
            self.queues[key].extend([error] * times)

    def valid_card(self) -> ModelReply:
        return self.valid(FIRST)

    def calls_for(self, key):
        return [c for c in self.calls if c["key"] == key]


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
