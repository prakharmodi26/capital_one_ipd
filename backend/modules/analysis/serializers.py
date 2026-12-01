"""Response shapes of the analysis run endpoints (ADR 0011, `docs/API_CONTRACT.md`).

A run carries no verdict, no score and no pass/fail: the contract ends at one validated
level and justification per rule (ADR 0019), plus a display-only photo summary. The `result`
document is versioned
(`result_version`) so old and new results can be read together.
"""

from rest_framework import serializers

from modules.analysis.contract import ATTEMPT_OUTCOMES, ERROR_CODES
from modules.analysis.models import AnalysisRun
from modules.guidelines import cards

ERROR_CODE_FIELD = {"choices": ERROR_CODES, "allow_null": True}


class SentimentSerializer(serializers.Serializer):
    label = serializers.ChoiceField(choices=cards.SENTIMENT_LABELS)
    analysis = serializers.CharField()


class PhotoSummarySerializer(serializers.Serializer):
    content_description = serializers.CharField()
    vibe_and_mood = serializers.CharField()
    sentiment = SentimentSerializer()
    mood_words = serializers.ListField(child=serializers.CharField())
    response_to_user = serializers.CharField(
        allow_null=True,
        help_text="The reply to the uploader's context. Null when no context was given. "
        "It answers from what is visible and never judges pass or fail.",
    )


PHOTO_SUMMARY_HELP = (
    "What the photo shows and how it feels, from its own model call. Display only: it never "
    "changes a rule's level. Null for a run saved without one."
)


class RuleAnswerSerializer(serializers.Serializer):
    """One answer per rule of the pinned card. The name and applies_to come from the card."""

    id = serializers.CharField(help_text="The rule's internal id from the pinned answer card.")
    name = serializers.CharField()
    applies_to = serializers.CharField(
        allow_null=True, help_text="The kind of photo the rule judges. Null for every photo."
    )
    level = serializers.ChoiceField(
        choices=cards.ANSWERS,
        help_text="meets, mixed or misses; or cannot_assess (the photo does not show enough) or "
        "not_applicable (the rule's subject is not in the photo).",
    )
    justification = serializers.CharField(
        allow_null=True,
        help_text="What the model saw that supports the level. Null when the picture-kind "
        "check decided the rule does not apply.",
    )
    decided_by = serializers.ChoiceField(
        choices=["model", "picture_kind_check"],
        help_text="model: the rule's own call. picture_kind_check: the photo is not the kind "
        "the rule applies to, so it is not applicable and the rule call's answer was dropped.",
    )


class FileFactsSerializer(serializers.Serializer):
    """Whitelisted facts about the original file. Absent facts are null, never guessed."""

    format = serializers.ChoiceField(choices=["JPEG", "PNG"])
    width = serializers.IntegerField()
    height = serializers.IntegerField()
    megapixels = serializers.FloatField()
    size_bytes = serializers.IntegerField()
    orientation = serializers.IntegerField(allow_null=True)
    color_space = serializers.CharField(
        allow_null=True, help_text="An enumerated name such as sRGB, never the profile text."
    )
    has_camera_data = serializers.BooleanField()
    focal_length_35mm = serializers.FloatField(allow_null=True)
    f_number = serializers.FloatField(allow_null=True)
    exposure_time_seconds = serializers.FloatField(allow_null=True)
    iso = serializers.IntegerField(allow_null=True)
    flash = serializers.CharField(allow_null=True)


class OlderAnswerSerializer(serializers.Serializer):
    id = serializers.CharField(allow_null=True)
    name = serializers.CharField(allow_null=True)
    answer = serializers.CharField(
        allow_null=True,
        help_text="As stored: 100, 75, 50, 25 or 0 on the older scale, or cannot_assess or "
        "not_applicable.",
    )
    evidence = serializers.CharField(allow_null=True)


class OlderResultSerializer(serializers.Serializer):
    """A result saved in the older result-1 format, read into its plain stored answers."""

    result_version = serializers.CharField()
    answers = OlderAnswerSerializer(many=True)
    file_facts = FileFactsSerializer(allow_null=True)


class RunResultSerializer(serializers.Serializer):
    """The validated model-derived document. Immutable once the run succeeded."""

    result_version = serializers.CharField(help_text="Version of this document's shape, result-2.")
    photo_summary = PhotoSummarySerializer(allow_null=True, help_text=PHOTO_SUMMARY_HELP)
    answers = RuleAnswerSerializer(many=True)
    file_facts = FileFactsSerializer()


class RunProvenanceSerializer(serializers.Serializer):
    guideline_version_id = serializers.UUIDField()
    guideline_sequence = serializers.IntegerField()
    guideline_content_hash = serializers.CharField()
    answer_card_version = serializers.CharField()
    prompt_template_version = serializers.CharField()
    output_schema_version = serializers.CharField()
    image_prep_version = serializers.CharField(allow_null=True)
    measurement_pack_version = serializers.CharField(allow_null=True)
    model_requested = serializers.CharField()
    model_returned = serializers.CharField(allow_null=True)
    request_params = serializers.DictField(
        help_text="Request parameters that are safe to store, such as temperature."
    )


class RunStateSerializer(serializers.Serializer):
    """The fields that tell where a run is. Shared by the run, its status and a submission."""

    status = serializers.ChoiceField(choices=AnalysisRun.Status.choices)
    try_count = serializers.IntegerField(
        help_text="Tries started in the current round. Shown as try N of max_tries. "
        "A manual retry starts a new round."
    )
    max_tries = serializers.IntegerField()
    retry_at = serializers.DateTimeField(
        allow_null=True, help_text="While queued and waiting to retry, when the next try is due."
    )
    error_code = serializers.ChoiceField(allow_null=True, choices=ERROR_CODES)
    error_message = serializers.CharField(
        allow_null=True, help_text="A fixed, safe sentence for the error code."
    )
    can_retry = serializers.BooleanField(
        allow_null=True,
        help_text="Set only when the run failed. A hint for the UI: whether to offer Retry. "
        "The server accepts a retry of any failed run.",
    )
    created_at = serializers.DateTimeField()
    started_at = serializers.DateTimeField(allow_null=True)
    finished_at = serializers.DateTimeField(allow_null=True)


class RunStatusSerializer(RunStateSerializer):
    """The light read for polling. It carries no queue position."""

    id = serializers.UUIDField()


class AnalysisRunSerializer(RunStateSerializer):
    id = serializers.UUIDField()
    submission_id = serializers.UUIDField()
    context = serializers.CharField(
        allow_null=True,
        help_text="The uploader's context, as submitted (at most 2,000 characters). "
        "Passed to every rule call.",
    )
    provenance = RunProvenanceSerializer()
    result = RunResultSerializer(
        allow_null=True, help_text="Null until the run succeeds, and for older results."
    )
    older_result = OlderResultSerializer(
        allow_null=True,
        help_text="Set instead of `result` for a run saved in the older result-1 format.",
    )
    measurements = serializers.JSONField(
        allow_null=True,
        help_text="Pixel measurements. Always null until the measurement work lands "
        "(ADR 0015); never sent to the model.",
    )
    version = serializers.IntegerField()


class AttemptSerializer(serializers.Serializer):
    """One try. The model request id and the raw replies are for admins only."""

    attempt_number = serializers.IntegerField(
        help_text="Counts up across the whole life of the run, including manual retries."
    )
    started_at = serializers.DateTimeField()
    finished_at = serializers.DateTimeField(allow_null=True)
    latency_ms = serializers.IntegerField(allow_null=True)
    outcome = serializers.ChoiceField(choices=ATTEMPT_OUTCOMES)
    error_code = serializers.ChoiceField(**ERROR_CODE_FIELD)
    model_request_id = serializers.CharField(
        allow_null=True, required=False, help_text="Admins only; omitted for everyone else."
    )
    raw_responses = serializers.DictField(
        child=serializers.CharField(allow_null=True),
        required=False,
        help_text="Admins only; omitted for everyone else. The raw reply text per call key "
        "(kinds, rules:<ids>); older attempts use the keys card and summary. Never written "
        "to logs.",
    )

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not self.context["request"].user.is_admin:
            data.pop("model_request_id", None)
            data.pop("raw_responses", None)
        return data
