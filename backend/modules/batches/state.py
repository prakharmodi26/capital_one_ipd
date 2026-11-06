"""Batch status, progress and finish time, derived from the photos' durable states (ADR 0014).

Nothing here is stored or counted by anyone: every number comes from the runs, so queue
contents, retries and crashes can never leave a counter wrong. A photo counts by the status
of its latest run, and a photo in a draft batch has no run yet.

The status is one SQL expression (`with_status`), so reading, filtering and acting on a batch
all use the same rule:

- `draft`: not started.
- `cancelling`: a cancel was asked for and a photo still runs.
- `processing`: a photo runs, or some photo has already been tried and others still wait.
- `queued`: started, and no photo has been tried yet.
- `completed`: no photo is queued or processing.
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from django.db.models import (
    Case,
    CharField,
    Count,
    Exists,
    Max,
    OuterRef,
    Q,
    QuerySet,
    Value,
    When,
)
from rest_framework.exceptions import NotFound

from modules.analysis.models import AnalysisRun
from modules.batches.contract import CANCELLING, COMPLETED, DRAFT, PROCESSING, QUEUED
from modules.batches.models import Batch, RejectedBatchItem
from modules.submissions.models import Submission
from shared.api.exceptions import Conflict

COUNTED_STATUSES = {
    AnalysisRun.Status.QUEUED,
    AnalysisRun.Status.PROCESSING,
    AnalysisRun.Status.SUCCEEDED,
    AnalysisRun.Status.FAILED,
    AnalysisRun.Status.CANCELLED,
}


def latest_runs() -> QuerySet[AnalysisRun]:
    """Each photo's newest run. Only that run says where the photo is."""
    newer = AnalysisRun.objects.filter(
        submission_id=OuterRef("submission_id"), created_at__gt=OuterRef("created_at")
    )
    return AnalysisRun.objects.filter(~Exists(newer))


def _has_run(**conditions) -> Exists:
    return Exists(latest_runs().filter(submission__batch=OuterRef("pk"), **conditions))


def with_status(batches: QuerySet[Batch]) -> QuerySet[Batch]:
    """Annotate each batch with `status`, derived from its photos' latest runs."""
    status = Case(
        When(started_at__isnull=True, then=Value(DRAFT)),
        When(Q(running=True, cancel_requested_at__isnull=False), then=Value(CANCELLING)),
        When(running=True, then=Value(PROCESSING)),
        When(Q(waiting=True, tried=False), then=Value(QUEUED)),
        When(waiting=True, then=Value(PROCESSING)),
        default=Value(COMPLETED),
        output_field=CharField(),
    )
    return batches.annotate(
        running=_has_run(status=AnalysisRun.Status.PROCESSING),
        waiting=_has_run(status=AnalysisRun.Status.QUEUED),
        tried=_has_run(attempts__isnull=False),
    ).annotate(status=status)


def batches() -> QuerySet[Batch]:
    """Batches with their status, creator and pinned guideline (without its large fields)."""
    return with_status(
        Batch.objects.select_related("created_by", "guideline_version").defer(
            "guideline_version__markdown",
            "guideline_version__parsed_definition",
            "guideline_version__answer_card",
        )
    )


def find_batch(batch_id: UUID) -> Batch:
    """The batch with its status, or 404."""
    batch = batches().filter(pk=batch_id).first()
    if batch is None:
        raise NotFound()
    return batch


def status_of(batch_id: UUID) -> str:
    return with_status(Batch.objects.filter(pk=batch_id)).values_list("status", flat=True).get()


@dataclass
class Counts:
    """What a batch holds, by the latest run of each photo."""

    accepted: int = 0
    rejected: int = 0
    queued: int = 0  # includes photos waiting to retry
    processing: int = 0
    succeeded: int = 0
    failed: int = 0
    cancelled: int = 0
    last_finished: datetime | None = None  # when the last photo that is done finished

    @property
    def progress(self) -> dict[str, int]:
        return {
            "total": self.accepted + self.rejected,
            "accepted": self.accepted,
            "rejected": self.rejected,
            "queued": self.queued,
            "processing": self.processing,
            "succeeded": self.succeeded,
            "failed": self.failed,
            "cancelled": self.cancelled,
        }


def counts_for(batch_ids: list[UUID]) -> dict[UUID, Counts]:
    """Progress of several batches in three queries, however many photos they hold."""
    counts = {batch_id: Counts() for batch_id in batch_ids}
    for row in (
        Submission.objects.filter(batch_id__in=batch_ids).values("batch_id").annotate(n=Count("pk"))
    ):
        counts[row["batch_id"]].accepted = row["n"]
    for row in (
        RejectedBatchItem.objects.filter(batch_id__in=batch_ids)
        .values("batch_id")
        .annotate(n=Count("pk"))
    ):
        counts[row["batch_id"]].rejected = row["n"]
    runs = (
        latest_runs()
        .filter(submission__batch_id__in=batch_ids)
        .values("submission__batch_id", "status")
        .annotate(n=Count("pk"), finished=Max("finished_at"))
    )
    for row in runs:
        item = counts[row["submission__batch_id"]]
        if row["status"] in COUNTED_STATUSES:
            setattr(item, row["status"], row["n"])
        if row["finished"] and (item.last_finished is None or row["finished"] > item.last_finished):
            item.last_finished = row["finished"]
    return counts


def allow_photo_retry(batch_id: UUID) -> None:
    """A failed photo of this batch may be retried by hand, unless the batch is cancelling.

    A retry after a finished cancel starts the batch's work again, so the old cancel request
    is cleared: it must not make the retried photo count as cancelled work. Call it under the
    batch row lock.
    """
    if status_of(batch_id) == CANCELLING:
        raise Conflict("BATCH_CANCELLING", "Wait for the batch's cancel to finish first.")
    Batch.objects.filter(pk=batch_id, cancel_requested_at__isnull=False).update(
        cancel_requested_at=None
    )


def cancel_requested_for_run(run_id: UUID) -> bool:
    """The run belongs to a batch whose cancel was asked for: it must not be tried again."""
    return AnalysisRun.objects.filter(
        pk=run_id, submission__batch__cancel_requested_at__isnull=False
    ).exists()
