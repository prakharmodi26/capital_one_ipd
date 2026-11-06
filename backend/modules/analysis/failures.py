"""How a failed try is described inside the worker.

The codes, their fixed safe messages and `can_retry` live in `contract.py`, because the API
documents them. This module adds what only the worker needs.
"""

# Only these are tried again by themselves: connection errors, timeouts, 429/5xx and a full
# model-call cap.
AUTOMATIC_RETRY_CODES = frozenset(
    {"model_unreachable", "model_timeout", "model_busy", "model_error"}
)


class AnalysisFailure(Exception):
    """A run's try failed. `code` is a key of `contract.FAILURES`; the rest is for the attempt
    record."""

    def __init__(self, code: str, notes: list[str] | None = None, outage: bool = False):
        super().__init__(code)
        self.code = code
        # Safe notes for the attempt record, such as "card: model output broke the schema".
        self.notes = notes or []
        # Whether the failing call looked like the model being down (not merely busy).
        self.outage = outage
