"""Fixed vocabulary of the analysis run contract (ADR 0011, `docs/API_CONTRACT.md`).

Plain constants shared by the serializers and the presenters, so the API documents one set of
failure codes, outcomes and limits. They are not database choices: nothing here changes the
schema.
"""

from typing import NamedTuple

from alignlyphotos.scorer import MAX_CONTEXT_CHARS  # noqa: F401 - one limit for API and prompts

RESULT_VERSION = "result-2"
# Results saved before rule levels: shown as stored, in their older format.
OLDER_RESULT_VERSION = "result-1"
MAX_TRIES = 3


class Failure(NamedTuple):
    message: str  # fixed and safe to show; never built from a model reply or an exception
    can_retry: bool


# Every failed run carries one of these codes (ADR 0011).
FAILURES = {
    "model_unreachable": Failure("The analysis service could not be reached.", True),
    "model_timeout": Failure("The analysis service took too long to answer.", True),
    "model_busy": Failure("The analysis service is busy right now.", True),
    "model_error": Failure("The analysis service reported an error.", True),
    "model_output_invalid": Failure(
        "The analysis service returned an answer that could not be used.", True
    ),
    "model_output_too_long": Failure(
        "The analysis service's answer was cut off because it was too long.", False
    ),
    "image_missing": Failure("The photo could not be found in storage.", False),
    "answer_card_missing": Failure("The brand guideline used has no answer card.", False),
    "answer_card_outdated": Failure(
        "The brand guideline used has an answer card in an older format.", False
    ),
    "abandoned": Failure("Analysis was interrupted and did not finish.", True),
    "internal_error": Failure("Something went wrong while analyzing this photo.", True),
}
ERROR_CODES = list(FAILURES)

# One try of a run. `retry_scheduled` is a transient failure that put the run back on the queue;
# `abandoned` is a try whose worker crashed.
ATTEMPT_OUTCOMES = ["running", "succeeded", "failed", "retry_scheduled", "abandoned"]
