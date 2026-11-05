"""Request and response shapes of the batch endpoints (ADR 0014, `docs/API_CONTRACT.md`)."""

from rest_framework import serializers

from modules.accounts.serializers import UserRefSerializer
from modules.analysis.contract import ERROR_CODES, MAX_CONTEXT_CHARS
from modules.analysis.models import AnalysisRun

BATCH_STATUSES = ["draft", "queued", "processing", "cancelling", "completed"]
REJECTION_CODES = ["unsupported_type", "too_large", "too_many_pixels", "unreadable"]
MAX_BATCH_NAME_CHARS = 120


class BatchProgressSerializer(serializers.Serializer):
    """Counts derived from the photos' durable states. `succeeded` is what the UI calls done."""

    total = serializers.IntegerField(help_text="Every photo record, accepted or rejected.")
    accepted = serializers.IntegerField()
    rejected = serializers.IntegerField()
    queued = serializers.IntegerField(help_text="Includes photos waiting to retry.")
    processing = serializers.IntegerField()
    succeeded = serializers.IntegerField()
    failed = serializers.IntegerField()
    cancelled = serializers.IntegerField()


class BatchSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    status = serializers.ChoiceField(choices=BATCH_STATUSES)
    context = serializers.CharField(
        allow_null=True,
        help_text="Context given at start, applied to every photo. Null while a draft.",
    )
    created_by = UserRefSerializer()
    created_at = serializers.DateTimeField()
    started_at = serializers.DateTimeField(allow_null=True)
    finished_at = serializers.DateTimeField(
        allow_null=True, help_text="Set while the batch is completed; cleared on retry."
    )
    guideline_version_id = serializers.UUIDField(
        allow_null=True, help_text="Pinned at start. Null while a draft."
    )
    guideline_sequence = serializers.IntegerField(allow_null=True)
    waiting_for_model = serializers.BooleanField(
        help_text="True while batch photos are held back because the model is down."
    )
    progress = BatchProgressSerializer()


class BatchCreateSerializer(serializers.Serializer):
    name = serializers.CharField(
        required=False,
        max_length=MAX_BATCH_NAME_CHARS,
        help_text="Optional. The server makes a dated name when it is left out.",
    )


class BatchStartSerializer(serializers.Serializer):
    context = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=MAX_CONTEXT_CHARS,
        help_text="Optional instructions and context for every photo, at most 2,000 characters.",
    )


class BatchUploadSerializer(serializers.Serializer):
    file = serializers.FileField()


class BatchPhotoSerializer(serializers.Serializer):
    """One file sent to a batch: either an accepted photo or a recorded rejection."""

    id = serializers.UUIDField()
    filename = serializers.CharField()
    size_bytes = serializers.IntegerField()
    state = serializers.ChoiceField(choices=["accepted", "rejected"])
    rejection_code = serializers.ChoiceField(allow_null=True, choices=REJECTION_CODES)
    rejection_message = serializers.CharField(allow_null=True)
    submission_id = serializers.UUIDField(allow_null=True, help_text="Null when rejected.")
    run_id = serializers.UUIDField(
        allow_null=True, help_text="Latest run. Null when rejected or while the batch is a draft."
    )
    status = serializers.ChoiceField(
        allow_null=True,
        choices=AnalysisRun.Status.choices,
        help_text="Status of the latest run. Null when rejected or while the batch is a draft.",
    )
    retry_at = serializers.DateTimeField(allow_null=True)
    error_code = serializers.ChoiceField(allow_null=True, choices=ERROR_CODES)
    error_message = serializers.CharField(allow_null=True)
    can_retry = serializers.BooleanField(allow_null=True)
    uploaded_by = UserRefSerializer()
    created_at = serializers.DateTimeField()


class BatchFilterSerializer(serializers.Serializer):
    created_by = serializers.UUIDField(required=False, help_text="A user id.")
    status = serializers.ChoiceField(choices=BATCH_STATUSES, required=False)


class BatchPhotoFilterSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[*(c for c, _ in AnalysisRun.Status.choices), "rejected"],
        required=False,
        help_text="A run status, or rejected.",
    )
