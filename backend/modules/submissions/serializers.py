from rest_framework import serializers

from modules.analysis.models import AnalysisRun, Verdict
from modules.submissions.models import Submission


class SubmissionSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    source = serializers.ChoiceField(choices=Submission.Source.choices)
    batch_id = serializers.UUIDField(allow_null=True)
    original_filename = serializers.CharField()
    uploaded_by = serializers.CharField()
    primary_run_id = serializers.UUIDField(allow_null=True)
    latest_run_id = serializers.UUIDField()
    status = serializers.ChoiceField(choices=AnalysisRun.Status.choices)
    effective_verdict = serializers.ChoiceField(choices=Verdict.choices, allow_null=True)
    version = serializers.IntegerField()
    created_at = serializers.DateTimeField()


class SubmissionCreateSerializer(serializers.Serializer):
    file = serializers.FileField()


class SubmissionAcceptedSerializer(serializers.Serializer):
    submission_id = serializers.UUIDField()
    run_id = serializers.UUIDField()
    status = serializers.ChoiceField(choices=AnalysisRun.Status.choices)


class HistoryFilterSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=AnalysisRun.Status.choices, required=False)
