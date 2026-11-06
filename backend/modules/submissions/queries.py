"""Reads of submissions for the list, detail and history endpoints.

A submission has runs; the list endpoints describe its latest run, which is the newest one by
creation time. A photo in a draft batch has a submission but no run yet, so it is in no list.
"""

from django.db.models import OuterRef, QuerySet, Subquery

from modules.analysis.models import AnalysisRun
from modules.submissions.models import Submission


def with_latest_run(queryset: QuerySet[Submission]) -> QuerySet[Submission]:
    """Add the latest run's id, status, error code and guideline version to each submission.

    They are null for a submission that has no run.
    """
    newest = AnalysisRun.objects.filter(submission=OuterRef("pk")).order_by("-created_at", "-id")
    return queryset.annotate(
        latest_run_id=Subquery(newest.values("pk")[:1]),
        latest_status=Subquery(newest.values("status")[:1]),
        latest_error_code=Subquery(newest.values("error_code")[:1]),
        latest_guideline_version_id=Subquery(newest.values("guideline_version_id")[:1]),
    )


def submissions() -> QuerySet[Submission]:
    """Every submission with its uploader and latest run, newest first."""
    return with_latest_run(Submission.objects.select_related("uploaded_by")).order_by(
        "-created_at", "-id"
    )


def started_submissions() -> QuerySet[Submission]:
    """The submissions that have a run, newest first. These are what the lists show."""
    return submissions().filter(latest_run_id__isnull=False)


def history(filters: dict) -> QuerySet[Submission]:
    """The started submissions that match `filters`, newest first.

    `filters` is the validated query of `GET /history` (`HistoryFilterSerializer`); every key
    is optional and they combine with AND. `status` and `guideline_version_id` are the latest
    run's, as the list rows show.
    """
    queryset = started_submissions()
    if "filename" in filters:
        queryset = queryset.filter(original_filename__icontains=filters["filename"])
    if "status" in filters:
        queryset = queryset.filter(latest_status=filters["status"])
    if "uploaded_by" in filters:
        queryset = queryset.filter(uploaded_by_id=filters["uploaded_by"])
    if "created_from" in filters:
        queryset = queryset.filter(created_at__gte=filters["created_from"])
    if "created_to" in filters:
        queryset = queryset.filter(created_at__lt=filters["created_to"])
    if "batch_id" in filters:
        queryset = queryset.filter(batch_id=filters["batch_id"])
    if "guideline_version_id" in filters:
        queryset = queryset.filter(latest_guideline_version_id=filters["guideline_version_id"])
    if "source" in filters:
        queryset = queryset.filter(source=filters["source"])
    return queryset
