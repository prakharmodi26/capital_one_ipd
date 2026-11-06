"""What the scheduling process does each tick. Postgres decides, Celery delivers.

Every run lives in Postgres. Each tick this module:

1. recovers runs whose worker died (the claim expired): the try is recorded as abandoned,
   then the run is queued again, or failed with `abandoned` after the last try;
2. probes the model while it is down and resumes sending when it answers;
3. sends due runs to the queues: new runs the API could not send, retries whose wait is
   over, and runs sent but never claimed. Live runs go to the live queue, batch runs to
   the bulk queue, and batch runs are held back while the model is down.

Rows are taken with `SELECT ... FOR UPDATE SKIP LOCKED` and every time comes from the
database clock, so two scheduling processes can run side by side without sending a run twice.
"""

import logging
from collections.abc import Callable
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import DateTimeField, ExpressionWrapper, Max, Q
from django.db.models.functions import Now

from modules.analysis import health
from modules.analysis.models import AnalysisAttempt, AnalysisRun
from modules.analysis.services import queue_for, send_run
from modules.submissions.models import Submission
from shared import vision

logger = logging.getLogger(__name__)

BATCH_SIZE = 200


def _ago(seconds: float):
    return ExpressionWrapper(Now() - timedelta(seconds=seconds), output_field=DateTimeField())


def recover_expired_claims(*, limit: int = BATCH_SIZE) -> dict[str, int]:
    """Give every run whose claim expired an abandoned try, then requeue or fail it."""
    counts = {"requeued": 0, "failed": 0}
    with transaction.atomic():
        expired = (
            AnalysisRun.objects.select_for_update(skip_locked=True, of=("self",))
            .filter(status=AnalysisRun.Status.PROCESSING, claim_expires_at__lt=Now())
            .order_by("claim_expires_at")[:limit]
        )
        for run in expired:
            counts["requeued" if _recover(run) else "failed"] += 1
    return counts


def _recover(run: AnalysisRun) -> bool:
    """Record the abandoned try. Returns True when the run goes back to the queue."""
    marked = AnalysisAttempt.objects.filter(
        analysis_run=run, outcome=AnalysisAttempt.Outcome.RUNNING
    ).update(
        outcome=AnalysisAttempt.Outcome.ABANDONED,
        error_code="abandoned",
        validation_errors=["the worker stopped before saving a result"],
        finished_at=Now(),
    )
    if not marked:  # a claim without its attempt row; keep the history complete anyway
        last = run.attempts.aggregate(last=Max("attempt_number"))["last"] or 0
        AnalysisAttempt.objects.create(
            analysis_run=run,
            attempt_number=last + 1,
            outcome=AnalysisAttempt.Outcome.ABANDONED,
            error_code="abandoned",
            finished_at=Now(),
        )
    release = {"claim_token": None, "claim_expires_at": None}
    if run.try_number < settings.ANALYSIS_MAX_TRIES:
        AnalysisRun.objects.filter(pk=run.pk).update(
            **release,
            status=AnalysisRun.Status.QUEUED,
            retry_at=None,
            sent_to_queue_at=None,
        )
        logger.warning(
            "Claim expired; run queued again",
            extra={"run_id": str(run.pk), "try": run.try_number},
        )
        return True
    AnalysisRun.objects.filter(pk=run.pk).update(
        **release,
        status=AnalysisRun.Status.FAILED,
        error_code="abandoned",
        partial_results=None,
        finished_at=Now(),
    )
    logger.warning("Claim expired on the last try; run failed", extra={"run_id": str(run.pk)})
    return False


def probe_model(answers: Callable[[], bool] = vision.model_answers) -> str | None:
    """While the model is down, ask it once per probe interval. Returns "up", "down" or None."""
    if not health.is_down() or not health.claim_probe():
        return None
    if answers():
        health.mark_up()
        return "up"
    return "down"


def send_due_runs(*, limit: int = BATCH_SIZE) -> int:
    """Send every run that is due and not already on a queue. Returns how many were sent."""
    live_only = health.is_down()  # batch photos wait while the model is down
    live = Q(live_retry=True) | Q(submission__source=Submission.Source.LIVE)
    sent = 0
    with transaction.atomic():
        due = (
            AnalysisRun.objects.select_for_update(skip_locked=True, of=("self",))
            .select_related("submission")
            .filter(status=AnalysisRun.Status.QUEUED)
            .filter(Q(retry_at__isnull=True) | Q(retry_at__lte=Now()))
            .filter(
                Q(sent_to_queue_at__isnull=True)
                | Q(sent_to_queue_at__lte=_ago(settings.ANALYSIS_UNCLAIMED_RESEND_SECONDS))
            )
            .order_by("created_at")
        )
        # Live photos first, so a long bulk backlog never delays them.
        for scope in (due.filter(live), None if live_only else due.exclude(live)):
            if scope is None:
                continue
            for run in scope[: limit - sent]:
                if not send_run(str(run.pk), queue_for(run)):
                    return sent  # the broker is down; try again next tick
                sent += 1
    return sent


def run_tick() -> dict:
    """One pass of the scheduling process."""
    recovered = recover_expired_claims()
    probe = probe_model()
    sent = send_due_runs()
    return {"recovered": recovered, "probe": probe, "sent": sent, "model_down": health.is_down()}
