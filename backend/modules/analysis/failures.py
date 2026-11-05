"""The ways an analysis run can fail, with a fixed safe message for each.

Every failed run carries one of these codes. The browser gets the code, the message and
`can_retry`; model output, guideline text and exception text never reach a message.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Failure:
    code: str
    message: str
    can_retry: bool


FAILURES = {
    f.code: f
    for f in (
        Failure(
            "model_unreachable",
            "The analysis service could not be reached. Try again in a moment.",
            True,
        ),
        Failure("model_timeout", "The analysis took too long. Try again.", True),
        Failure("model_busy", "The analysis service is busy. Try again in a moment.", True),
        Failure("model_error", "The analysis service had a problem. Try again.", True),
        Failure(
            "model_output_invalid",
            "The analysis service gave an answer that could not be used. Try again.",
            True,
        ),
        Failure(
            "model_output_too_long",
            "The analysis answer was cut off because it was too long, so trying again "
            "will not help.",
            False,
        ),
        Failure("image_missing", "The photo is no longer in storage.", False),
        Failure(
            "answer_card_missing",
            "The guideline for this photo has no answer card, so it cannot be analyzed.",
            False,
        ),
        Failure(
            "abandoned",
            "The analysis was interrupted more than once and ran out of tries. Try again.",
            True,
        ),
        Failure(
            "internal_error",
            "Something went wrong while analyzing the photo. Try again.",
            True,
        ),
    )
}

# Only these are tried again by themselves: connection errors, timeouts and 429/5xx.
AUTOMATIC_RETRY_CODES = frozenset(
    {"model_unreachable", "model_timeout", "model_busy", "model_error"}
)


def failure_for(code: str) -> Failure:
    """The failure for a stored code. An unknown code reads as an internal error."""
    return FAILURES.get(code) or FAILURES["internal_error"]


class AnalysisFailure(Exception):
    """A run's try failed. `code` is a key of FAILURES; the rest is for the attempt record."""

    def __init__(self, code: str, notes: list[str] | None = None, outage: bool = False):
        super().__init__(code)
        self.code = code
        # Safe notes for the attempt record, such as "card: model output broke the schema".
        self.notes = notes or []
        # Whether the failing call looked like the model being down (not merely busy).
        self.outage = outage
