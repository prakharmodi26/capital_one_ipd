"""Stored submissions as the plain dicts `SubmissionSerializer` reads (ADR 0014).

The serializers fix the response shapes (`docs/API_CONTRACT.md`). A submission row read through
`queries` carries its latest run's id, status and error code as annotations; this maps it onto
those shapes.
"""

from modules.analysis.presenters import failure_fields
from modules.submissions.models import Submission


def submission_data(submission: Submission) -> dict:
    """A submission from `queries.submissions()`. The run fields describe its latest run and
    are null for a photo in a draft batch, which has no run yet."""
    return {
        "id": submission.pk,
        "source": submission.source,
        "batch_id": submission.batch_id,
        "original_filename": submission.original_filename,
        "uploaded_by": submission.uploaded_by,
        "primary_run_id": submission.primary_analysis_run_id,
        "latest_run_id": submission.latest_run_id,
        "status": submission.latest_status,
        **failure_fields(submission.latest_status, submission.latest_error_code),
        "version": submission.version,
        "created_at": submission.created_at,
    }
