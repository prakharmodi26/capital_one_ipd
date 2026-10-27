"""Answer-card generations: start one, let a worker fill it, read its status.

A generation is temporary. It belongs to the admin who started it and lives in
the cache (Redis) for a couple of hours, never in Postgres. The card only becomes
durable when the admin saves it together with a guideline version.
"""

import logging
import uuid

from django.core.cache import cache
from django.utils import timezone
from rest_framework.exceptions import NotFound

from config.celery import LIVE_QUEUE

logger = logging.getLogger(__name__)

GENERATION_TTL_SECONDS = 2 * 60 * 60


class Status:
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


# Fields the API may return. The guideline text and the owner stay server-side.
PUBLIC_FIELDS = (
    "id",
    "status",
    "created_at",
    "finished_at",
    "card",
    "quote_warnings",
    "attempts",
    "error",
)


def _key(generation_id) -> str:
    return f"answer-card-generation:{generation_id}"


def public(record: dict) -> dict:
    return {field: record.get(field) for field in PUBLIC_FIELDS}


def load(generation_id) -> dict | None:
    """Internal read for the worker. No ownership check."""
    return cache.get(_key(generation_id))


def _store(record: dict) -> None:
    cache.set(_key(record["id"]), record, GENERATION_TTL_SECONDS)


def start(*, markdown: str, actor) -> dict:
    """Record a running generation and queue the compile. Returns the public view."""
    from modules.guidelines.tasks import compile_answer_card

    record = {
        "id": str(uuid.uuid4()),
        "owner_id": str(actor.pk),
        "status": Status.RUNNING,
        "created_at": timezone.now().isoformat(),
        "markdown": markdown,
    }
    _store(record)
    # The live queue: an admin is waiting in the editor, like a live analysis.
    compile_answer_card.apply_async(args=[record["id"]], queue=LIVE_QUEUE)
    logger.info("Answer card generation queued", extra={"generation_id": record["id"]})
    return public(record)


def get_for(generation_id, *, actor) -> dict:
    """Public view of a generation, only for the admin who started it."""
    record = load(generation_id)
    if record is None or record["owner_id"] != str(actor.pk):
        # Someone else's generation looks exactly like an expired or unknown one.
        raise NotFound()
    return public(record)


def finish(generation_id, *, status: str, **fields) -> None:
    """Store the outcome. The guideline text is dropped once the work is done."""
    record = load(generation_id)
    if record is None:
        return  # expired while compiling, so nobody is waiting for it any more
    record.pop("markdown", None)
    record.update(status=status, finished_at=timezone.now().isoformat(), **fields)
    _store(record)
