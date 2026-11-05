from rest_framework import serializers

from modules.accounts.serializers import UserRefSerializer
from modules.analysis.contract import ERROR_CODES, MAX_CONTEXT_CHARS
from modules.analysis.models import AnalysisRun
from modules.submissions.models import Submission


class SubmissionSerializer(serializers.Serializer):
    """One uploaded photo. The run fields describe its latest run; there is no verdict."""

    id = serializers.UUIDField()
    source = serializers.ChoiceField(choices=Submission.Source.choices)
    batch_id = serializers.UUIDField(allow_null=True)
    original_filename = serializers.CharField()
    uploaded_by = UserRefSerializer()
    context = serializers.CharField(
        allow_null=True, help_text="The context given with the upload, from the latest run."
    )
    guideline_version_id = serializers.UUIDField(
        allow_null=True, help_text="The guideline the latest run is pinned to."
    )
    guideline_sequence = serializers.IntegerField(allow_null=True)
    primary_run_id = serializers.UUIDField(allow_null=True)
    latest_run_id = serializers.UUIDField(
        allow_null=True, help_text="Null for a photo in a draft batch, which has no run yet."
    )
    status = serializers.ChoiceField(
        choices=AnalysisRun.Status.choices,
        allow_null=True,
        help_text="Status of the latest run. Null for a photo in a draft batch.",
    )
    error_code = serializers.ChoiceField(allow_null=True, choices=ERROR_CODES)
    error_message = serializers.CharField(allow_null=True)
    can_retry = serializers.BooleanField(allow_null=True)
    version = serializers.IntegerField()
    created_at = serializers.DateTimeField()


class SubmissionCreateSerializer(serializers.Serializer):
    file = serializers.FileField()
    context = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=MAX_CONTEXT_CHARS,
        help_text="Optional instructions and context for this photo, at most 2,000 characters.",
    )


class SubmissionAcceptedSerializer(serializers.Serializer):
    submission_id = serializers.UUIDField()
    run_id = serializers.UUIDField()
    status = serializers.ChoiceField(choices=AnalysisRun.Status.choices)


class HistoryFilterSerializer(serializers.Serializer):
    """Query parameters of GET /history. All optional, combined with AND."""

    filename = serializers.CharField(required=False, help_text="Case-insensitive contains.")
    status = serializers.ChoiceField(choices=AnalysisRun.Status.choices, required=False)
    uploaded_by = serializers.UUIDField(required=False, help_text="A user id.")
    created_from = serializers.DateTimeField(required=False, help_text="Inclusive, ISO 8601.")
    created_to = serializers.DateTimeField(required=False, help_text="Exclusive, ISO 8601.")
    batch_id = serializers.UUIDField(required=False)
    guideline_version_id = serializers.UUIDField(required=False)
    source = serializers.ChoiceField(choices=Submission.Source.choices, required=False)
