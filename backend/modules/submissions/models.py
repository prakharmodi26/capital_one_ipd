import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class ImageBlob(models.Model):
    """Reusable physical image content. Object keys are never exposed publicly."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sha256 = models.CharField(max_length=64, db_index=True)
    original_key = models.CharField(max_length=512)
    derived_keys = models.JSONField(default=dict, blank=True)
    mime_type = models.CharField(max_length=32)
    size_bytes = models.PositiveBigIntegerField()
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()
    orientation = models.PositiveSmallIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    purged_at = models.DateTimeField(null=True, blank=True)


class Submission(models.Model):
    class Source(models.TextChoices):
        LIVE = "live"
        BATCH = "batch"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source = models.CharField(max_length=8, choices=Source.choices)
    # Set for a photo uploaded into a batch. A photo in a draft batch has no run yet.
    batch = models.ForeignKey(
        "batches.Batch",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="submissions",
    )
    image_blob = models.ForeignKey(ImageBlob, on_delete=models.PROTECT, related_name="submissions")
    original_filename = models.CharField(max_length=255)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="submissions"
    )
    primary_analysis_run = models.ForeignKey(
        "analysis.AnalysisRun", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["-created_at"]
