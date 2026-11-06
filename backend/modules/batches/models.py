import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from modules.batches.contract import MAX_BATCH_NAME_CHARS, REJECTIONS
from shared.models import AppendOnlyModel


class Batch(models.Model):
    """A group of photos analyzed together. Membership is its submissions plus its rejected items.

    Status, progress and `finished_at` are not stored: they derive from the photos' runs
    (`modules/batches/state.py`). Only what the people did is: when it started, which guideline
    version it pinned, and when a cancel was asked for.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=MAX_BATCH_NAME_CHARS)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="batches"
    )
    # Given at start and copied onto every run. Blank when none was given.
    context = models.TextField(blank=True, default="")
    # Pinned at start together with `started_at`, which also locks the membership.
    guideline_version = models.ForeignKey(
        "guidelines.GuidelineVersion",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    started_at = models.DateTimeField(null=True, blank=True)
    # Set when a cancel is asked for. Cleared when failed photos are retried afterwards.
    cancel_requested_at = models.DateTimeField(null=True, blank=True)
    # Optimistic version: raised by every state change, always under the row lock.
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["created_by", "-created_at"], name="batch_creator_idx")]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(started_at__isnull=True, guideline_version__isnull=True)
                | models.Q(started_at__isnull=False, guideline_version__isnull=False),
                name="batch_start_pins_guideline",
            ),
            models.CheckConstraint(
                condition=models.Q(cancel_requested_at__isnull=True)
                | models.Q(started_at__isnull=False),
                name="batch_cancel_needs_start",
            ),
        ]


class RejectedBatchItem(AppendOnlyModel):
    """A file sent to a draft batch that failed the upload checks (ADR 0014).

    It has no image and no submission, so it needs its own record. It is immutable and is
    deleted with its batch.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name="rejected_items")
    filename = models.CharField(max_length=255)
    size_bytes = models.PositiveBigIntegerField()
    rejection_code = models.CharField(max_length=24, choices=[(c, c) for c in REJECTIONS])
    rejection_message = models.CharField(max_length=200)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["batch", "created_at"], name="rejected_batch_idx")]
