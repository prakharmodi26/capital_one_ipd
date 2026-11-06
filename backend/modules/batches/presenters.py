"""Stored batches and photos as the plain dicts the contract serializers read."""

from modules.analysis import health
from modules.analysis import presenters as analysis_presenters
from modules.analysis.models import AnalysisRun
from modules.batches import state
from modules.batches.contract import COMPLETED, PROCESSING, QUEUED
from modules.batches.models import Batch, RejectedBatchItem
from modules.submissions.models import Submission

NO_RUN = {
    "run_id": None,
    "status": None,
    "retry_at": None,
    "error_code": None,
    "error_message": None,
    "can_retry": None,
}


def user_ref(user) -> dict:
    return {"id": user.pk, "username": user.username}


def batch_data(batch: Batch, counts: state.Counts, *, model_down: bool) -> dict:
    """One batch. `batch` comes from `state.batches()`, so it carries its derived `status`."""
    started = batch.started_at is not None
    guideline = batch.guideline_version
    return {
        "id": batch.pk,
        "name": batch.name,
        "status": batch.status,
        "context": (batch.context or None) if started else None,
        "created_by": user_ref(batch.created_by),
        "created_at": batch.created_at,
        "started_at": batch.started_at,
        "finished_at": counts.last_finished if batch.status == COMPLETED else None,
        "guideline_version_id": guideline.pk if guideline else None,
        "guideline_sequence": guideline.sequence if guideline else None,
        # Batch photos wait, without burning tries, while the scheduler holds them back.
        "waiting_for_model": model_down
        and batch.status in (QUEUED, PROCESSING)
        and counts.queued > 0,
        "progress": counts.progress,
    }


def batches_data(batches: list[Batch]) -> list[dict]:
    counts = state.counts_for([batch.pk for batch in batches])
    model_down = health.is_down()
    return [batch_data(b, counts[b.pk], model_down=model_down) for b in batches]


def _accepted(submission: Submission, run: AnalysisRun | None) -> dict:
    run_fields = NO_RUN
    if run is not None:
        status = analysis_presenters.run_state(run)
        run_fields = {
            "run_id": run.pk,
            **{k: status[k] for k in ("status", "retry_at", "error_code", "error_message")},
            "can_retry": status["can_retry"],
        }
    return {
        "id": submission.pk,
        "filename": submission.original_filename,
        "size_bytes": submission.image_blob.size_bytes,
        "state": "accepted",
        "rejection_code": None,
        "rejection_message": None,
        "submission_id": submission.pk,
        **run_fields,
        "uploaded_by": user_ref(submission.uploaded_by),
        "created_at": submission.created_at,
    }


def _rejected(item: RejectedBatchItem) -> dict:
    return {
        "id": item.pk,
        "filename": item.filename,
        "size_bytes": item.size_bytes,
        "state": "rejected",
        "rejection_code": item.rejection_code,
        "rejection_message": item.rejection_message,
        "submission_id": None,
        **NO_RUN,
        "uploaded_by": user_ref(item.uploaded_by),
        "created_at": item.created_at,
    }


def photo_data(item: Submission | RejectedBatchItem) -> dict:
    """One photo record as it stands right after it was uploaded: no run yet."""
    if isinstance(item, RejectedBatchItem):
        return _rejected(item)
    return _accepted(item, None)


def photos_data(rows: list[dict]) -> list[dict]:
    """The photos of one page of `{"id", "kind"}` rows, in the order of the rows."""
    accepted_ids = [row["id"] for row in rows if row["kind"] == "accepted"]
    rejected_ids = [row["id"] for row in rows if row["kind"] == "rejected"]
    submissions = {
        s.pk: s
        for s in Submission.objects.filter(pk__in=accepted_ids).select_related(
            "image_blob", "uploaded_by"
        )
    }
    runs = {
        run.submission_id: run for run in state.latest_runs().filter(submission_id__in=accepted_ids)
    }
    rejected = {
        i.pk: i
        for i in RejectedBatchItem.objects.filter(pk__in=rejected_ids).select_related("uploaded_by")
    }
    return [
        _accepted(submissions[row["id"]], runs.get(row["id"]))
        if row["kind"] == "accepted"
        else _rejected(rejected[row["id"]])
        for row in rows
    ]
