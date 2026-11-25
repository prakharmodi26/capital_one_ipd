"""Batch actions (ADR 0014).

Each action runs in one transaction under the batch row lock. That lock is what keeps the
membership still once a batch has started and keeps the photo cap exact while a few
uploads arrive at once. Whenever an action also touches runs, the batch row is locked first.

Starting only queues the runs. The scheduling process sends them to the workers fairly
between users (`modules/analysis/scheduling.py`), which is what makes cancel instant: nothing
has to be taken back out of Redis.
"""

import logging
import uuid
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.db.models.functions import Now
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, UnsupportedMediaType

from modules.analysis import services as analysis_services
from modules.analysis.models import AnalysisRun
from modules.audit.models import AuditEvent
from modules.batches import state
from modules.batches.contract import (
    CANCELLING,
    COMPLETED,
    DRAFT,
    REJECTIONS,
)
from modules.batches.models import Batch, RejectedBatchItem
from modules.guidelines.models import ActiveGuideline
from modules.guidelines.services import require_scoring_supported
from modules.submissions.models import Submission
from modules.submissions.services import ensure_derivatives, store_original
from shared.api.exceptions import Conflict, PayloadTooLarge
from shared.api.request_id import get_request_id
from shared.images import ImageRejected, read_validated_image

logger = logging.getLogger(__name__)


def create_batch(*, actor, name: str | None = None) -> Batch:
    """A new draft. Without a name the server makes a dated one."""
    return Batch.objects.create(
        name=name or f"Batch {timezone.now():%Y-%m-%d %H:%M} UTC", created_by=actor
    )


def ensure_can_act(batch: Batch, actor) -> None:
    """Only the batch's creator or an admin may upload into, start, cancel or retry a batch."""
    if actor.pk != batch.created_by_id and not actor.is_admin:
        raise PermissionDenied("Only the person who created this batch or an admin can do this.")


def _lock(batch_id: uuid.UUID) -> Batch:
    batch = Batch.objects.select_for_update().filter(pk=batch_id).first()
    if batch is None:
        raise NotFound()
    return batch


def _audit(actor, action: str, batch: Batch, before: dict, after: dict) -> None:
    request_id = get_request_id()
    AuditEvent.objects.create(
        actor=actor,
        action=action,
        target_type="batch",
        target_id=str(batch.pk),
        before=before,
        after=after,
        correlation_id=uuid.UUID(request_id) if request_id else None,
    )


def _ensure_room(batch: Batch) -> None:
    """The batch is still a draft and has room for one more photo record. Call it locked."""
    if batch.started_at is not None:
        raise Conflict("BATCH_NOT_DRAFT", "This batch has started and cannot take more photos.")
    records = (
        Submission.objects.filter(batch=batch).count()
        + RejectedBatchItem.objects.filter(batch=batch).count()
    )
    if records >= settings.BATCH_MAX_PHOTOS:
        raise Conflict(
            "BATCH_FULL",
            f"A batch holds at most {settings.BATCH_MAX_PHOTOS:,} photos, including skipped files.",
        )


def add_photo(*, batch_id: uuid.UUID, upload, actor) -> Submission | RejectedBatchItem:
    """Check and store one photo of a draft batch, or record why it was rejected.

    A bad file is not an error: it becomes a `RejectedBatchItem` (no image is stored) and the
    caller answers 201 with it, so it still shows after a refresh. Storage being down is an
    error, because the photo could be fine.
    """
    batch = Batch.objects.filter(pk=batch_id).first()
    if batch is None:
        raise NotFound()
    ensure_can_act(batch, actor)
    _ensure_room(batch)  # a quick refusal before the file is read; checked again under the lock

    filename = Path(upload.name or "").name[:255] or "unnamed"
    rejection, blob = None, None
    try:
        image = read_validated_image(upload)
        blob = store_original(image)
        ensure_derivatives(blob, image.data)
    except PayloadTooLarge:
        rejection = "too_large"
    except ImageRejected as exc:
        rejection = exc.reason
    except UnsupportedMediaType:  # the photo decoded but image preparation could not read it
        rejection = "unreadable"

    with transaction.atomic():
        locked = _lock(batch_id)
        _ensure_room(locked)
        if rejection:
            item = RejectedBatchItem.objects.create(
                batch=locked,
                filename=filename,
                size_bytes=upload.size,
                rejection_code=rejection,
                rejection_message=REJECTIONS[rejection],
                uploaded_by=actor,
            )
            logger.info(
                "Batch photo rejected",
                extra={"batch_id": str(batch_id), "rejection_code": rejection},
            )
            return item
        return Submission.objects.create(
            source=Submission.Source.BATCH,
            batch=locked,
            image_blob=blob,
            original_filename=filename,
            uploaded_by=actor,
        )


def start_batch(*, batch_id: uuid.UUID, actor, context: str = "") -> Batch:
    """Pin the active guideline, lock the membership and queue a run for every accepted photo.

    The runs are created queued and not sent: the scheduler sends them.
    """
    with transaction.atomic():
        batch = _lock(batch_id)
        ensure_can_act(batch, actor)
        if batch.started_at is not None:
            raise Conflict("BATCH_NOT_DRAFT", "This batch has already started.")
        photos = list(Submission.objects.filter(batch=batch).order_by("created_at", "id"))
        if not photos:
            raise Conflict("BATCH_EMPTY", "Add at least one accepted photo before starting.")
        pointer = ActiveGuideline.objects.select_related("guideline_version").filter(pk=1).first()
        if pointer is None:
            raise Conflict("NO_ACTIVE_GUIDELINE", "Save a brand guideline before starting a batch.")
        version = pointer.guideline_version
        if not version.answer_card:
            raise Conflict(
                "NO_ANSWER_CARD",
                "The active guideline has no answer card. Save it again with a card before "
                "starting a batch.",
            )
        require_scoring_supported(version.answer_card)
        AnalysisRun.objects.bulk_create(
            AnalysisRun(submission=photo, guideline_version=version, context=context)
            for photo in photos
        )
        Batch.objects.filter(pk=batch.pk).update(
            started_at=Now(),
            guideline_version=version,
            context=context,
            version=F("version") + 1,
        )
        _audit(
            actor,
            "batch.start",
            batch,
            {"status": DRAFT},
            {"queued": len(photos), "guideline_sequence": version.sequence},
        )
    logger.info("Batch started", extra={"batch_id": str(batch_id), "photos": len(photos)})
    return state.find_batch(batch_id)


def cancel_batch(*, batch_id: uuid.UUID, actor) -> Batch:
    """Cancel every queued or retry-waiting photo at once. Photos that run finish."""
    with transaction.atomic():
        batch = _lock(batch_id)
        ensure_can_act(batch, actor)
        if batch.started_at is None:
            raise Conflict("BATCH_NOT_STARTED", "A draft batch has nothing to cancel.")
        status = state.status_of(batch_id)
        if status in (COMPLETED, CANCELLING):
            raise Conflict("BATCH_NOT_CANCELLABLE", "This batch has nothing left to cancel.")
        cancelled = analysis_services.cancel_queued_runs(
            AnalysisRun.objects.filter(submission__batch=batch)
        )
        Batch.objects.filter(pk=batch.pk).update(
            cancel_requested_at=Now(), version=F("version") + 1
        )
        _audit(actor, "batch.cancel", batch, {"status": status}, {"cancelled": cancelled})
    logger.info("Batch cancelled", extra={"batch_id": str(batch_id), "cancelled": cancelled})
    return state.find_batch(batch_id)


def retry_failures(*, batch_id: uuid.UUID, actor) -> Batch:
    """Queue every failed photo again, whatever its `can_retry`, through the fair rotation."""
    with transaction.atomic():
        batch = _lock(batch_id)
        ensure_can_act(batch, actor)
        if batch.started_at is None:
            raise Conflict("BATCH_NOT_STARTED", "A draft batch has no failed photos.")
        if state.status_of(batch_id) == CANCELLING:
            raise Conflict("BATCH_CANCELLING", "Wait for the cancel to finish first.")
        failed = state.latest_runs().filter(
            submission__batch=batch, status=AnalysisRun.Status.FAILED
        )
        queued = analysis_services.requeue_failed_runs(
            AnalysisRun.objects.filter(pk__in=failed.values("pk"))
        )
        if not queued:
            raise Conflict("NOTHING_TO_RETRY", "This batch has no failed photos.")
        # Work starts again: an earlier cancel must not apply to the retried photos.
        Batch.objects.filter(pk=batch.pk).update(cancel_requested_at=None, version=F("version") + 1)
        _audit(actor, "batch.retry_failures", batch, {"failed": queued}, {"queued": queued})
    logger.info("Batch failures retried", extra={"batch_id": str(batch_id), "queued": queued})
    return state.find_batch(batch_id)
