from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers


class GuidelineVersionSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    sequence = serializers.IntegerField()
    markdown = serializers.CharField()
    contract_version = serializers.CharField()
    content_hash = serializers.CharField()
    created_by = serializers.CharField(source="created_by.username")
    created_at = serializers.DateTimeField()
    is_active = serializers.BooleanField()
    answer_card = serializers.SerializerMethodField()

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_answer_card(self, version):
        # Returned as stored: a card-meta-4 card, an older card (card-meta-2 or card-meta-3,
        # readable but not usable for new analyses), or null for versions saved before cards.
        return version.answer_card or None


class GuidelineSaveSerializer(serializers.Serializer):
    markdown = serializers.CharField(trim_whitespace=False, allow_blank=True, default="")
    expected_sequence = serializers.IntegerField(min_value=0)
    # The card-meta-4 rules, written by hand or drafted by POST /guidelines/answer-cards.
    answer_card = serializers.JSONField(required=False, allow_null=True)


class GuidelineActivateSerializer(serializers.Serializer):
    expected_sequence = serializers.IntegerField(min_value=0, required=False)


class AnswerCardStartSerializer(serializers.Serializer):
    # Same limit as the compiler: the prompt plus the card must fit the model context.
    markdown = serializers.CharField(trim_whitespace=False, max_length=60_000)

    def validate_markdown(self, value):
        if not value.strip():
            raise serializers.ValidationError("This field may not be blank.")
        return value


class AnswerCardErrorSerializer(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField()
    problems = serializers.ListField(child=serializers.CharField(), required=False)


class AnswerCardGenerationSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    status = serializers.ChoiceField(choices=["running", "succeeded", "failed"])
    created_at = serializers.DateTimeField()
    finished_at = serializers.DateTimeField(allow_null=True)
    card = serializers.JSONField(allow_null=True)
    attempts = serializers.IntegerField(allow_null=True)
    error = AnswerCardErrorSerializer(allow_null=True)
