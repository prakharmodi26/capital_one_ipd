import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from kombu.exceptions import OperationalError as BrokerUnavailable

from config.celery import BULK_QUEUE, LIVE_QUEUE
from modules.analysis.models import AnalysisRun
from modules.analysis.tasks import run_analysis
from modules.submissions.models import Submission

logger = logging.getLogger(__name__)


def queue_for(run: AnalysisRun) -> str:
    """Live submissions get the live queue; batch items share the bulk queue."""
    return LIVE_QUEUE if run.submission.source == Submission.Source.LIVE else BULK_QUEUE


def enqueue_run(run: AnalysisRun) -> None:
    """Queue a persisted run after the surrounding transaction commits.

    The run row is the durable record; the queue message only carries its ID, so
    a worker never sees a run that is not yet visible in Postgres.
    """
    queue = queue_for(run)
    run_id = str(run.pk)
    transaction.on_commit(lambda: _send(run_id, queue))


def _send(run_id: str, queue: str) -> None:
    """Send the queue message. A broker outage must not fail a request that already saved.

    The run stays `queued` in Postgres, and `requeue_stale_runs` sends it again later.
    """
    try:
        run_analysis.apply_async(args=[run_id], queue=queue)
    except BrokerUnavailable:
        logger.warning(
            "Queue message not sent; the reconcile sweep will resend it",
            extra={"run_id": run_id, "queue": queue},
        )


def requeue_stale_runs(*, limit: int = 500) -> int:
    """Re-send runs still `queued` in Postgres after the grace period.

    Redis is transient, so a message can be lost (broker rebuilt, crash between
    commit and send). Postgres is the truth: any run still queued after the grace
    period is sent again. A duplicate message is harmless because a worker skips
    runs that are no longer queued.
    """
    cutoff = timezone.now() - timedelta(seconds=settings.ANALYSIS_RECONCILE_AFTER_SECONDS)
    stale = (
        AnalysisRun.objects.filter(status=AnalysisRun.Status.QUEUED, created_at__lt=cutoff)
        .select_related("submission")
        .order_by("created_at")[:limit]
    )
    count = 0
    for run in stale:
        enqueue_run(run)
        count += 1
    return count
