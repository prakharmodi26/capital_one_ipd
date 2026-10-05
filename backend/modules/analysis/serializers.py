from rest_framework import serializers

from modules.analysis.models import AnalysisRun, Verdict


class CharacteristicSerializer(serializers.Serializer):
    name = serializers.ChoiceField(choices=["lighting", "color_balance", "focal_point", "framing"])
    assessment = serializers.ChoiceField(choices=["pass", "fail", "not_applicable", "uncertain"])
    explanation = serializers.CharField()
    evidence = serializers.ListField(child=serializers.CharField())


class AnalysisResultSerializer(serializers.Serializer):
    summary = serializers.CharField()
    characteristics = CharacteristicSerializer(many=True)


class AnalysisRunSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    submission_id = serializers.UUIDField()
    status = serializers.ChoiceField(choices=AnalysisRun.Status.choices)
    guideline_version_id = serializers.UUIDField()
    model_requested = serializers.CharField()
    prompt_template_version = serializers.CharField()
    output_schema_version = serializers.CharField()
    decision_policy_version = serializers.CharField()
    result = AnalysisResultSerializer(allow_null=True)
    computed_verdict = serializers.ChoiceField(choices=Verdict.choices, allow_null=True)
    effective_verdict = serializers.ChoiceField(choices=Verdict.choices, allow_null=True)
    version = serializers.IntegerField()
    created_at = serializers.DateTimeField()
    started_at = serializers.DateTimeField(allow_null=True)
    finished_at = serializers.DateTimeField(allow_null=True)
    error_category = serializers.CharField(allow_null=True)


class RunStatusSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    status = serializers.ChoiceField(choices=AnalysisRun.Status.choices)
    started_at = serializers.DateTimeField(allow_null=True)
    finished_at = serializers.DateTimeField(allow_null=True)
    error_category = serializers.CharField(allow_null=True)
