"""Stored runs and attempts as the plain dicts the contract serializers read.

`serializers.py` fixes the response shapes (ADR 0011, `docs/API_CONTRACT.md`). These
functions map the stored rows onto the plain dicts those serializers read.
"""

from django.conf import settings

from modules.analysis import card_analysis
from modules.analysis.brand_score import brand_score
from modules.analysis.contract import FAILURES, RESULT_VERSION
from modules.analysis.models import AnalysisAttempt, AnalysisRun

NO_FAILURE = {"error_code": None, "error_message": None, "can_retry": None}


def failure_fields(status: str | None, error_code: str | None) -> dict:
    """The failure fields. Set only for a failed run, with the fixed message of its code."""
    if status != AnalysisRun.Status.FAILED:
        return NO_FAILURE
    code = error_code if error_code in FAILURES else "internal_error"
    failure = FAILURES[code]
    return {"error_code": code, "error_message": failure.message, "can_retry": failure.can_retry}


def _failure(run: AnalysisRun) -> dict:
    return failure_fields(run.status, run.error_code)


def run_state(run: AnalysisRun) -> dict:
    """The fields that tell where a run is. `try_count` is the model's `try_number`."""
    return {
        "status": run.status,
        "try_count": run.try_number,
        "max_tries": settings.ANALYSIS_MAX_TRIES,
        "retry_at": run.retry_at,
        **_failure(run),
        "created_at": run.created_at,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
    }


def run_status(run: AnalysisRun) -> dict:
    return {"id": run.pk, **run_state(run)}


def _provenance(run: AnalysisRun) -> dict:
    """What produced the run. Until a try has recorded its own values, the prompt, schema and
    model are the ones the next try will use."""
    guideline = run.guideline_version
    return {
        "guideline_version_id": guideline.pk,
        "guideline_sequence": guideline.sequence,
        "guideline_content_hash": guideline.content_hash,
        "answer_card_version": (guideline.answer_card or {}).get("card_version", ""),
        "prompt_template_version": run.prompt_template_version or card_analysis.PROMPT_VERSION,
        "output_schema_version": run.output_schema_version or RESULT_VERSION,
        "image_prep_version": run.request_params.get("prep_version") or None,
        "measurement_pack_version": run.measurement_pack_version or None,
        "model_requested": run.model_requested or settings.VISION_MODEL_NAME,
        "model_returned": run.model_returned or None,
        "request_params": run.request_params,
    }


def run_detail(run: AnalysisRun) -> dict:
    return {
        "id": run.pk,
        "submission_id": run.submission_id,
        "context": run.context or None,
        **run_state(run),
        "provenance": _provenance(run),
        "result": run.result,
        "brand_score": brand_score((run.result or {}).get("answers")),
        "measurements": run.measurements,
        "version": run.version,
    }


def _request_ids(attempt: AnalysisAttempt) -> str | None:
    """The model's request ids of the try's calls, card first, comma separated."""
    ids = [(attempt.calls.get(name) or {}).get("model_request_id") for name in ("card", "summary")]
    return ", ".join(i for i in ids if i) or None


def attempt_data(attempt: AnalysisAttempt, *, with_raw: bool) -> dict:
    """One try. The model request ids and the raw replies are included only `with_raw`
    (admins), so they never reach a serializer for anyone else."""
    data = {
        "attempt_number": attempt.attempt_number,
        "started_at": attempt.started_at,
        "finished_at": attempt.finished_at,
        "latency_ms": attempt.latency_ms,
        "outcome": attempt.outcome,
        "error_code": attempt.error_code or None,
    }
    if with_raw:
        data["model_request_id"] = _request_ids(attempt)
        data["raw_responses"] = {
            "card": attempt.raw_card_reply,
            "summary": attempt.raw_summary_reply,
        }
    return data
