import uuid

from django.db import models
from django.utils import timezone


class Verdict(models.TextChoices):
    NEEDS_REVIEW = "needs_review"
    ALIGNED = "aligned"
    NOT_ALIGNED = "not_aligned"


class AnalysisRun(models.Model):
    class Status(models.TextChoices):
        PENDING_UPLOAD = "pending_upload"
        QUEUED = "queued"
        PROCESSING = "processing"
        SUCCEEDED = "succeeded"
        FAILED = "failed"
        CANCELLED = "cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    submission = models.ForeignKey(
        "submissions.Submission", on_delete=models.PROTECT, related_name="runs"
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.QUEUED)
    guideline_version = models.ForeignKey(
        "guidelines.GuidelineVersion", on_delete=models.PROTECT, related_name="+"
    )

    prompt_template_version = models.CharField(max_length=32, blank=True)
    rendered_prompt_hash = models.CharField(max_length=64, blank=True)
    output_schema_version = models.CharField(max_length=32, blank=True)
    decision_policy_version = models.CharField(max_length=32, blank=True)
    model_requested = models.CharField(max_length=128, blank=True)
    model_returned = models.CharField(max_length=128, blank=True)
    request_params = models.JSONField(default=dict, blank=True)
    measurement_pack_version = models.CharField(max_length=32, blank=True)
    measurements = models.JSONField(null=True, blank=True)
    metadata_used = models.JSONField(null=True, blank=True)
    subject_grounding = models.JSONField(null=True, blank=True)

    result = models.JSONField(null=True, blank=True)
    computed_verdict = models.CharField(  # noqa: DJ001 - null means "no verdict yet"
        max_length=16, choices=Verdict.choices, null=True, blank=True
    )
    effective_verdict = models.CharField(  # noqa: DJ001
        max_length=16, choices=Verdict.choices, null=True, blank=True
    )
    reused_from = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    version = models.PositiveIntegerField(default=1)

    created_at = models.DateTimeField(default=timezone.now, editable=False)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class AnalysisAttempt(models.Model):
    """One execution attempt. Raw responses are admin-only and never logged."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    analysis_run = models.ForeignKey(AnalysisRun, on_delete=models.CASCADE, related_name="attempts")
    attempt_number = models.PositiveSmallIntegerField()
    started_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)
    outcome = models.CharField(max_length=24, blank=True)
    error_category = models.CharField(max_length=48, blank=True)
    validation_errors = models.JSONField(null=True, blank=True)
    model_request_id = models.CharField(max_length=128, blank=True)
    latency_ms = models.PositiveIntegerField(null=True, blank=True)
    raw_response = models.TextField(null=True, blank=True)  # noqa: DJ001 - absent vs empty

    class Meta:
        ordering = ["attempt_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["analysis_run", "attempt_number"], name="attempt_number_unique_per_run"
            )
        ]
