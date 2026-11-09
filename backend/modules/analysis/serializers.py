"""Response shapes of the analysis run endpoints (ADR 0011, `docs/API_CONTRACT.md`).

A run carries no verdict and no pass/fail: the contract ends at a validated answer card and
photo summary (ADR 0015). The `result` document is versioned (`result_version`) so old and new
results can be read together.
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


class CriterionAnswerSerializer(serializers.Serializer):
    """One answer per criterion of the pinned card. Weight and must_pass come from the card."""

    id = serializers.CharField(help_text="The criterion id from the pinned answer card.")
    name = serializers.CharField()
    weight = serializers.ChoiceField(choices=cards.WEIGHTS)
    must_pass = serializers.BooleanField()
    answer = serializers.ChoiceField(choices=cards.SCORE5_ANSWERS)
    score = serializers.IntegerField(
        allow_null=True,
        help_text="100, 75, 50, 25 or 0. Null for cannot_assess and not_applicable.",
    )
    confidence = serializers.FloatField(
        allow_null=True,
        help_text="Probability the model gave the chosen answer (0 to 1), uncalibrated. "
        "Null when the model gave no log-probabilities.",
    )
    score_probabilities = serializers.DictField(
        child=serializers.FloatField(),
        allow_null=True,
        help_text="Probability of every possible answer, keyed by answer. "
        "Null when the model gave no log-probabilities.",
    )
    evidence = serializers.CharField()


class MustPassMissSerializer(serializers.Serializer):
    id = serializers.CharField()
    name = serializers.CharField()
    score = serializers.IntegerField()


class BrandScoreSerializer(serializers.Serializer):
    """One number per photo. Weighted average of the criterion scores (ADR 0018)."""

    score_version = serializers.CharField(help_text="Version of the formula, score-2.")
    score = serializers.IntegerField(
        allow_null=True,
        help_text="0 to 100. High weight counts 3, medium 2, low 1. Capped when a must-pass "
        "criterion scored below 100 (see `cap`). Null when no criterion got a number.",
    )
    uncapped_score = serializers.IntegerField(
        allow_null=True, help_text="The weighted average before the must-pass cap."
    )
    capped = serializers.BooleanField(
        help_text="True when a must-pass criterion below 100 lowered the score to the cap."
    )
    cap = serializers.IntegerField(
        allow_null=True,
        help_text="Highest score allowed: 80 when the worst must-pass criterion scored 75, "
        "60 for 50, 40 for 25 or 0. Null when every must-pass criterion scored 100.",
    )
    scored_count = serializers.IntegerField(help_text="Criteria that got 100, 75, 50, 25 or 0.")
    not_scored_count = serializers.IntegerField(
        help_text="Criteria answered cannot_assess or not_applicable, left out of the score."
    )
    must_pass_misses = MustPassMissSerializer(
        many=True, help_text="Must-pass criteria that scored below 100, in card order."
    )


class MoodAnswerSerializer(serializers.Serializer):
    id = serializers.CharField()
    positive_word = serializers.CharField()
    opposite_word = serializers.CharField()
    answer = serializers.ChoiceField(choices=cards.MOOD_ANSWERS)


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


class RunResultSerializer(serializers.Serializer):
    """The validated model-derived document. Immutable once the run succeeded."""

    result_version = serializers.CharField(help_text="Version of this document's shape.")
    photo_summary = PhotoSummarySerializer()
    answers = CriterionAnswerSerializer(many=True)
    mood = MoodAnswerSerializer(many=True)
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
        "Passed to both model calls.",
    )
    provenance = RunProvenanceSerializer()
    result = RunResultSerializer(allow_null=True)
    brand_score = BrandScoreSerializer(
        allow_null=True,
        help_text="Weighted brand match score worked out from `result.answers` when read. "
        "Null until the run has answers. Not a pass or fail (ADR 0018).",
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
        help_text="Admins only; omitted for everyone else. Keys: card and summary. "
        "Never written to logs.",
    )

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not self.context["request"].user.is_admin:
            data.pop("model_request_id", None)
            data.pop("raw_responses", None)
        return data
