"""Queueing and state changes of analysis runs.

Postgres holds every run and decides what happens to it. Redis only carries the run id,
and the scheduling process (`manage.py run_scheduler`) sends whatever has not been sent.
"""

import logging
import uuid

from django.db import transaction
from django.db.models.functions import Now
from django.shortcuts import get_object_or_404
from kombu.exceptions import OperationalError as BrokerUnavailable
from rest_framework.exceptions import PermissionDenied

from config.celery import BULK_QUEUE, LIVE_QUEUE
from modules.analysis.models import AnalysisRun
from modules.analysis.tasks import run_analysis
from modules.audit.models import AuditEvent
from modules.batches import state as batch_state
from modules.batches.models import Batch
from modules.submissions.models import Submission
from shared.api.exceptions import Conflict
from shared.api.request_id import get_request_id

logger = logging.getLogger(__name__)


def queue_for(run: AnalysisRun) -> str:
    """Live submissions and runs retried by hand get the live queue; batch items the bulk queue."""
    live = run.live_retry or run.submission.source == Submission.Source.LIVE
    return LIVE_QUEUE if live else BULK_QUEUE


def is_batch_run(run: AnalysisRun) -> bool:
    """A run that takes its turn in the bulk rotation and pauses while the model is down."""
    return queue_for(run) == BULK_QUEUE


def enqueue_run(run: AnalysisRun) -> None:
    """Queue a persisted run after the surrounding transaction commits.

    The run row is the durable record; the queue message only carries its ID, so
    a worker never sees a run that is not yet visible in Postgres.
    """
    queue = queue_for(run)
    run_id = str(run.pk)
    transaction.on_commit(lambda: send_run(run_id, queue))


def send_run(run_id: str, queue: str) -> bool:
    """Send the queue message and mark the run as sent.

    A broker outage must not fail a request that already saved. The run stays unsent in
    Postgres, and the scheduling process sends it on its next tick.
    """
    try:
        run_analysis.apply_async(args=[run_id], queue=queue)
    except BrokerUnavailable:
        logger.warning(
            "Queue message not sent; the scheduler will send it",
            extra={"run_id": run_id, "queue": queue},
        )
        return False
    AnalysisRun.objects.filter(pk=run_id, status=AnalysisRun.Status.QUEUED).update(
        sent_to_queue_at=Now()
    )
    return True


def cancel_queued_runs(runs) -> int:
    """Cancel the runs of this queryset that have not started, including ones waiting to retry.

    Takes effect at once. A run a worker already holds is not touched: it finishes. A
    message still in Redis for a cancelled run is skipped when a worker picks it up.
    Returns how many runs were cancelled.
    """
    return runs.filter(status=AnalysisRun.Status.QUEUED).update(
        status=AnalysisRun.Status.CANCELLED,
        retry_at=None,
        sent_to_queue_at=None,
        finished_at=Now(),
    )


def cancel_queued_run(run_id) -> bool:
    return bool(cancel_queued_runs(AnalysisRun.objects.filter(pk=run_id)))


# A failed run goes back to the queue with a fresh round of tries. Its attempts stay on record.
FRESH_ROUND = {
    "status": AnalysisRun.Status.QUEUED,
    "try_number": 0,
    "error_code": "",
    "retry_at": None,
    "sent_to_queue_at": None,
    "claim_token": None,
    "claim_expires_at": None,
    "partial_results": None,  # a retry asks the model again for both answers
    "started_at": None,
    "finished_at": None,
}


def requeue_failed_runs(runs) -> int:
    """Send the failed runs of this queryset through the fair batch rotation again.

    They keep their pinned guideline and card. The scheduler sends them, round-robin with
    the other batches. Returns how many runs were queued.
    """
    return runs.filter(status=AnalysisRun.Status.FAILED).update(**FRESH_ROUND, live_retry=False)


def retry_run(run_id, *, actor) -> AnalysisRun:
    """The Retry button: send one failed photo through the pipeline again.

    It keeps the run's pinned guideline and card, starts a new round of tries with the
    attempts of the failure still on record, and goes to the live queue (even for a
    batch photo). Only the photo's uploader or an admin may use it, and only on a failed
    run: a second press finds the run already queued and gets 409.
    """
    with transaction.atomic():
        # The batch row is locked before the run row, as the batch actions do, so a photo
        # retry and "retry failures" on the same batch cannot wait on each other.
        batch_id = (
            Submission.objects.filter(runs__pk=run_id).values_list("batch_id", flat=True).first()
        )
        if batch_id:
            Batch.objects.select_for_update().filter(pk=batch_id).first()
        run = get_object_or_404(
            AnalysisRun.objects.select_for_update(of=("self",)).select_related("submission"),
            pk=run_id,
        )
        if actor.pk != run.submission.uploaded_by_id and not actor.is_admin:
            raise PermissionDenied("Only the person who uploaded this photo or an admin can retry.")
        if run.status != AnalysisRun.Status.FAILED:
            raise Conflict("RUN_NOT_FAILED", "Only a failed analysis can be retried.")
        if batch_id:
            batch_state.allow_photo_retry(batch_id)
        previous_code = run.error_code
        for field, value in FRESH_ROUND.items():
            setattr(run, field, value)
        run.live_retry = True
        run.save()
        request_id = get_request_id()
        AuditEvent.objects.create(
            actor=actor,
            action="analysis.retry",
            target_type="analysis_run",
            target_id=str(run.pk),
            before={"status": "failed", "error_code": previous_code},
            after={"status": "queued", "queue": LIVE_QUEUE},
            correlation_id=uuid.UUID(request_id) if request_id else None,
        )
        enqueue_run(run)
    return run


def audit_raw_reply_access(actor, run_id, attempt_numbers: list[int]) -> None:
    """Record that an admin read the raw model replies of these tries (restricted access)."""
    request_id = get_request_id()
    AuditEvent.objects.create(
        actor=actor,
        action="analysis.raw_replies_read",
        target_type="analysis_run",
        target_id=str(run_id),
        after={"attempts": attempt_numbers},
        correlation_id=uuid.UUID(request_id) if request_id else None,
    )
