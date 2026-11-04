"""Live uploads: store the original once, then record who submitted it and queue a run."""

import logging
from pathlib import Path

from django.db import transaction

from modules.analysis.models import AnalysisRun
from modules.analysis.services import enqueue_run
from modules.guidelines.models import ActiveGuideline
from modules.submissions.models import ImageBlob, Submission
from shared.api.exceptions import Conflict, StorageServiceError
from shared.images import read_validated_image
from shared.storage import StorageUnavailable, StoredObjectMissing, get_storage

logger = logging.getLogger(__name__)


def original_key(sha256: str, extension: str) -> str:
    """Where an original lives in the bucket. Content-addressed, so equal bytes share a key."""
    return f"originals/{sha256[:2]}/{sha256}{extension}"


def store_original(image) -> ImageBlob:
    """Return the blob for these bytes, uploading them only the first time they are seen."""
    blob = ImageBlob.objects.filter(sha256=image.sha256, purged_at__isnull=True).first()
    if blob is not None:
        return blob
    key = original_key(image.sha256, image.extension)
    try:
        get_storage().put(key, image.data, image.mime_type)
    except StorageUnavailable:
        raise StorageServiceError() from None
    return ImageBlob.objects.create(
        sha256=image.sha256,
        original_key=key,
        mime_type=image.mime_type,
        size_bytes=len(image.data),
        width=image.width,
        height=image.height,
        orientation=image.orientation,
    )


def create_live_submission(*, upload, actor) -> tuple[Submission, AnalysisRun]:
    """Validate, store, then create the submission and a queued run in one transaction.

    The run is pinned to the guideline that is active right now. Storage happens
    before the transaction: if the database write fails afterwards, the stored
    object is reused by the next upload of the same bytes.
    """
    image = read_validated_image(upload)
    pointer = ActiveGuideline.objects.select_related("guideline_version").filter(pk=1).first()
    if pointer is None:
        raise Conflict("NO_ACTIVE_GUIDELINE", "Save a brand guideline before uploading photos.")
    blob = store_original(image)
    with transaction.atomic():
        submission = Submission.objects.create(
            source=Submission.Source.LIVE,
            image_blob=blob,
            original_filename=Path(upload.name).name[:255],
            uploaded_by=actor,
        )
        run = AnalysisRun.objects.create(
            submission=submission, guideline_version=pointer.guideline_version
        )
        enqueue_run(run)  # sent after commit, so the worker always finds the row
    logger.info(
        "Submission stored",
        extra={"submission_id": str(submission.pk), "run_id": str(run.pk)},
    )
    return submission, run


def open_original(submission: Submission):
    """A readable stream of the stored original. 404s and 503s are raised by the caller."""
    blob = submission.image_blob
    if blob.purged_at is not None:
        raise StoredObjectMissing
    try:
        return get_storage().open(blob.original_key)
    except StorageUnavailable:
        raise StorageServiceError() from None
