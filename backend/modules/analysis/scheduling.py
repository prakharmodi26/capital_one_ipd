"""What the scheduling process does each tick. Postgres decides, Celery delivers.

Every run lives in Postgres. Each tick this module:

1. recovers runs whose worker died (the claim expired): the try is recorded as abandoned,
   then the run is queued again, or failed with `abandoned` after the last try;
2. probes the model while it is down and resumes sending when it answers;
3. cancels queued runs left in a batch whose cancel was asked for (`cancel_leftover_runs`);
4. sends due runs to the queues: new runs the API could not send, retries whose wait is
   over, and runs sent but never claimed. Live runs go to the live queue and are never held
   back. Batch runs go to the bulk queue only up to the queue's capacity, chosen fairly
   between users (`top_up_batch_queue`), and are held back while the model is down.

Rows are taken with `SELECT ... FOR UPDATE SKIP LOCKED` and every time comes from the
database clock, so two scheduling processes can run side by side without sending a run twice.
"""

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from django.conf import settings
from django.db import connection, transaction
from django.db.models import (
    DateTimeField,
    ExpressionWrapper,
    F,
    Max,
    Q,
    Window,
)
from django.db.models.functions import Now, RowNumber

from modules.analysis import health
from modules.analysis.models import AnalysisAttempt, AnalysisRun
from modules.analysis.services import cancel_queued_runs, queue_for, send_run
from modules.batches import state as batch_state
from modules.submissions.models import Submission
from shared import vision

logger = logging.getLogger(__name__)

BATCH_SIZE = 200
# Held by the one scheduler that is topping up the bulk queue, so the free-slot count and the
# sends are never decided by two schedulers at once.
TOP_UP_LOCK_KEY = 0x62617463  # "batc"
# How far back the fair order looks for a user's latest batch send. A user who is sending
# has one inside it; a user without one goes first, like a user who never had a send.
LAST_SEND_WINDOW_SECONDS = 60 * 60


def _ago(seconds: float):
    return ExpressionWrapper(Now() - timedelta(seconds=seconds), output_field=DateTimeField())


def recover_expired_claims(*, limit: int = BATCH_SIZE) -> dict[str, int]:
    """Give every run whose claim expired an abandoned try, then requeue or fail it."""
    counts = {"requeued": 0, "failed": 0, "cancelled": 0}
    with transaction.atomic():
        expired = (
            AnalysisRun.objects.select_for_update(skip_locked=True, of=("self",))
            .filter(status=AnalysisRun.Status.PROCESSING, claim_expires_at__lt=Now())
            .order_by("claim_expires_at")[:limit]
        )
        for run in expired:
            counts[_recover(run)] += 1
    return counts


def _recover(run: AnalysisRun) -> str:
    """Record the abandoned try. Returns what became of the run: requeued, failed or cancelled."""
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
    if run.try_number < settings.ANALYSIS_MAX_TRIES and batch_state.cancel_requested_for_run(
        run.pk
    ):
        # The batch was cancelled while this try ran, so the run ends instead of being tried again.
        AnalysisRun.objects.filter(pk=run.pk).update(
            **release,
            status=AnalysisRun.Status.CANCELLED,
            partial_results=None,
            finished_at=Now(),
        )
        logger.warning(
            "Claim expired in a cancelled batch; run cancelled", extra={"run_id": str(run.pk)}
        )
        return "cancelled"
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
        return "requeued"
    AnalysisRun.objects.filter(pk=run.pk).update(
        **release,
        status=AnalysisRun.Status.FAILED,
        error_code="abandoned",
        partial_results=None,
        finished_at=Now(),
    )
    logger.warning("Claim expired on the last try; run failed", extra={"run_id": str(run.pk)})
    return "failed"


def probe_model(answers: Callable[[], bool] = vision.model_answers) -> str | None:
    """While the model is down, ask it once per probe interval. Returns "up", "down" or None."""
    if not health.is_down() or not health.claim_probe():
        return None
    if answers():
        health.mark_up()
        return "up"
    return "down"


def _due(*, resend_only: bool = False):
    """Queued runs whose retry wait is over and that are not on a queue (or were sent so long
    ago that the message is presumed lost). `resend_only` keeps just the ones sent before."""
    due = (
        AnalysisRun.objects.select_for_update(skip_locked=True, of=("self",))
        .select_related("submission")
        .filter(status=AnalysisRun.Status.QUEUED)
        .filter(Q(retry_at__isnull=True) | Q(retry_at__lte=Now()))
    )
    if resend_only:
        return due.filter(sent_to_queue_at__lte=_ago(settings.ANALYSIS_UNCLAIMED_RESEND_SECONDS))
    return due.filter(
        Q(sent_to_queue_at__isnull=True)
        | Q(sent_to_queue_at__lte=_ago(settings.ANALYSIS_UNCLAIMED_RESEND_SECONDS))
    )


def cancel_leftover_runs(*, limit: int = BATCH_SIZE) -> int:
    """Cancel queued runs of batches whose cancel was asked for. Call it in a transaction.

    A try that ends, or a claim that is recovered, while a cancel is still being saved can
    queue its run again after the cancel looked for queued runs. Retrying a failed photo, or a
    batch's failures, clears the cancel in the transaction that queues them again, so any
    such run is left over.
    """
    leftovers = list(
        AnalysisRun.objects.select_for_update(skip_locked=True, of=("self",))
        .filter(
            status=AnalysisRun.Status.QUEUED,
            submission__batch__cancel_requested_at__isnull=False,
        )
        .values_list("pk", flat=True)[:limit]
    )
    if not leftovers:
        return 0
    cancelled = cancel_queued_runs(AnalysisRun.objects.filter(pk__in=leftovers))
    logger.warning("Queued runs of a cancelled batch were cancelled", extra={"runs": cancelled})
    return cancelled


# A batch photo takes its turn in the bulk rotation. A photo retried by hand goes to the live
# queue like any live photo, so it is neither held back nor counted against the bulk capacity.
IS_LIVE = Q(live_retry=True) | Q(submission__source=Submission.Source.LIVE)


def send_due_runs(*, limit: int = BATCH_SIZE) -> int:
    """Cancel what a cancelled batch left queued, send every due live run, resend batch runs
    the workers never claimed, and top up the bulk queue. Returns how many messages were sent."""
    sent = 0
    with transaction.atomic():
        cancel_leftover_runs(limit=limit)
        for run in _due().filter(IS_LIVE).order_by("created_at")[:limit]:
            if not send_run(str(run.pk), queue_for(run)):
                return sent  # the broker is down; try again next tick
            sent += 1
        if health.is_down():  # batch photos wait while the model is down
            return sent
        # A batch run sent long ago still holds its slot of the capacity: send it again as is.
        resend = _due(resend_only=True).exclude(IS_LIVE).order_by("created_at")
        for run in resend[: max(limit - sent, 0)]:
            if not send_run(str(run.pk), queue_for(run)):
                return sent
            sent += 1
    return sent + top_up_batch_queue(limit=max(limit - sent, 0))


def _in_flight_batch_runs() -> int:
    """Batch runs that hold a slot: running, or sent to the queue and not yet claimed."""
    return (
        AnalysisRun.objects.exclude(IS_LIVE)
        .filter(
            Q(status=AnalysisRun.Status.PROCESSING)
            | Q(status=AnalysisRun.Status.QUEUED, sent_to_queue_at__isnull=False)
        )
        .count()
    )


def _fair_order(limit: int) -> list:
    """The ids of the next batch runs to send, in the order to send them.

    Round-robin between users: every user with a waiting photo gets one before anyone gets a
    second. In each round the user whose most recent batch send is oldest goes first (a user
    with no send in the last `LAST_SEND_WINDOW_SECONDS` comes before all), then the one whose
    batch started first. Within a user the oldest batch goes first, then its oldest photo. The
    user is the batch's creator.
    """
    owner = F("submission__batch__created_by_id")
    started = F("submission__batch__started_at")
    waiting = (
        AnalysisRun.objects.exclude(IS_LIVE)
        .filter(status=AnalysisRun.Status.QUEUED, sent_to_queue_at__isnull=True)
        .filter(Q(retry_at__isnull=True) | Q(retry_at__lte=Now()))
        .annotate(
            turn=Window(
                RowNumber(),
                partition_by=[owner],
                order_by=[
                    started.asc(nulls_first=True),
                    F("submission__batch_id").asc(nulls_first=True),
                    F("submission__created_at").asc(),
                    F("pk").asc(),
                ],
            )
        )
        .filter(turn__lte=limit)  # nobody can get more than `limit` of the next sends
    )
    rows = list(waiting.values_list("pk", "submission__batch__created_by_id", "turn", started))
    last_send = dict(
        AnalysisRun.objects.exclude(IS_LIVE)
        .filter(
            sent_to_queue_at__gte=_ago(LAST_SEND_WINDOW_SECONDS),
            submission__batch__created_by_id__in={row[1] for row in rows},
        )
        .values_list("submission__batch__created_by_id")
        .annotate(latest=Max("sent_to_queue_at"))
    )
    first = datetime.min.replace(tzinfo=UTC)  # sorts before every real time

    def position(row):
        run_id, owner_id, turn, batch_started = row
        sent = last_send.get(owner_id)
        return (turn, sent or first, batch_started or first, str(owner_id), str(run_id))

    return [row[0] for row in sorted(rows, key=position)[:limit]]


def top_up_batch_queue(*, limit: int = BATCH_SIZE) -> int:
    """Send batch runs until the bulk queue holds `ANALYSIS_BATCH_QUEUE_CAPACITY` of them.

    The capacity is the batch workers' slots, so a user's big batch never sits in front of a
    smaller one: runs wait in Postgres and are sent here, a few at a time, in fair order. Only
    one scheduler tops up at a time (an advisory lock); a second one skips the tick.
    """
    if limit <= 0:
        return 0
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_xact_lock(%s)", [TOP_UP_LOCK_KEY])
            if not cursor.fetchone()[0]:
                return 0
        free = settings.ANALYSIS_BATCH_QUEUE_CAPACITY - _in_flight_batch_runs()
        if free <= 0:
            return 0
        order = _fair_order(min(free, limit))
        # Lock the chosen runs, skipping any that were cancelled, claimed or taken meanwhile.
        runs = {
            run.pk: run
            for run in _due()
            .select_related("submission__batch")
            .filter(pk__in=order, sent_to_queue_at__isnull=True)
        }
        sent = 0
        for run_id in order:
            run = runs.get(run_id)
            if run is None:
                continue
            if not send_run(str(run.pk), queue_for(run)):
                break  # the broker is down; try again next tick
            logger.info(
                "Batch run sent",
                extra={
                    "run_id": str(run.pk),
                    "batch_id": str(run.submission.batch_id),
                    "owner_id": str(run.submission.batch.created_by_id)
                    if run.submission.batch_id
                    else None,
                },
            )
            sent += 1
    return sent


def run_tick() -> dict:
    """One pass of the scheduling process."""
    recovered = recover_expired_claims()
    probe = probe_model()
    sent = send_due_runs()
    return {"recovered": recovered, "probe": probe, "sent": sent, "model_down": health.is_down()}
