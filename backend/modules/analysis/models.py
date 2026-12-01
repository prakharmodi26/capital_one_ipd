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

    # What the uploader wrote for this photo (at most 2,000 characters), exactly as submitted.
    context = models.TextField(blank=True, default="")
    # The versioned result envelope of a successful run (modules/analysis/pipeline.py).
    result = models.JSONField(null=True, blank=True)
    # The valid replies of a try's model calls, kept while the failed calls are retried:
    # {"prompt_version", "copy", "calls": {<call key>: {...}}}. Cleared when the run succeeds
    # or is retried by hand.
    partial_results = models.JSONField(null=True, blank=True)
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

    # Scheduling. Postgres decides when a run is sent, claimed and retried; Redis only
    # carries the run id. All of these times come from the database clock.
    # Tries used in the current round (0 while waiting for the first). A retry by hand
    # starts a new round.
    try_number = models.PositiveSmallIntegerField(default=0)
    # Set while the run waits to be tried again. A worker cannot claim it before then.
    retry_at = models.DateTimeField(null=True, blank=True)
    # Set when the run is put on a queue, cleared when it must be sent again.
    sent_to_queue_at = models.DateTimeField(null=True, blank=True)
    # The Retry button sends the run to the live queue even for a batch photo.
    live_retry = models.BooleanField(default=False)
    # Only the holder of this token may save a result. It expires if the worker dies.
    claim_token = models.UUIDField(null=True, blank=True)
    claim_expires_at = models.DateTimeField(null=True, blank=True)
    # Why a failed run failed (modules/analysis/contract.py). The message is fixed per code.
    error_code = models.CharField(max_length=32, blank=True)

    created_at = models.DateTimeField(default=timezone.now, editable=False)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["status", "retry_at", "sent_to_queue_at"], name="run_schedule_idx"
            ),
            models.Index(fields=["status", "claim_expires_at"], name="run_claim_idx"),
        ]


class AnalysisAttempt(models.Model):
    """One try at a run. Raw replies are admin-only and never logged.

    A try is written when a worker claims the run (`outcome` is `running`) and finished
    when the worker saves, or by the scheduler when the claim expires. Finished attempts
    are never changed.
    """

    class Outcome(models.TextChoices):
        RUNNING = "running"
        SUCCEEDED = "succeeded"
        RETRY_SCHEDULED = "retry_scheduled"
        FAILED = "failed"
        ABANDONED = "abandoned"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    analysis_run = models.ForeignKey(AnalysisRun, on_delete=models.CASCADE, related_name="attempts")
    attempt_number = models.PositiveSmallIntegerField()
    started_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)
    outcome = models.CharField(max_length=24, choices=Outcome.choices, blank=True)
    error_code = models.CharField(max_length=48, blank=True)
    validation_errors = models.JSONField(null=True, blank=True)
    # Per call key ("kinds", "rules:<ids>"): {"status", "error_code", "latency_ms",
    # "model_request_id"}. Attempts before result-2 used the keys "card" and "summary".
    calls = models.JSONField(default=dict, blank=True)
    latency_ms = models.PositiveIntegerField(null=True, blank=True)
    # Raw replies per call key: {"content", "logprobs"}. Attempts before result-2 kept the
    # two raw replies in the text fields below instead.
    raw_replies = models.JSONField(null=True, blank=True)
    raw_card_reply = models.TextField(null=True, blank=True)  # noqa: DJ001 - absent vs empty
    raw_summary_reply = models.TextField(null=True, blank=True)  # noqa: DJ001

    class Meta:
        ordering = ["attempt_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["analysis_run", "attempt_number"], name="attempt_number_unique_per_run"
            )
        ]


class ModelHealth(models.Model):
    """Whether the vision model is answering (always row id=1).

    Workers add every outage-type failure (cannot connect, timeout, 5xx) and clear the count
    on any answer. At the threshold the model counts as down: the scheduler stops sending
    batch photos and probes the model until it answers.
    """

    id = models.PositiveSmallIntegerField(primary_key=True, default=1)
    consecutive_failures = models.PositiveIntegerField(default=0)
    is_down = models.BooleanField(default=False)
    down_since = models.DateTimeField(null=True, blank=True)
    last_probe_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(id=1), name="model_health_singleton")
        ]
