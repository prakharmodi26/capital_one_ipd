"""Process one analysis run end to end. Celery tasks only call `process`.

1. Claim: switch the run from `queued` to `processing` atomically, with a claim token.
2. Prepare: load the stored model copy of the photo (made once per image).
3. Call: the card call and the summary call run in parallel. A call whose valid reply a
   previous try kept is not repeated.
4. Check: stop reason, full schema, every criterion answered exactly once, sanitized strings.
5. Save: only the claim holder may write. A run succeeds only when both replies are valid.
   Otherwise the run is queued again with a retry time (connection errors, timeouts,
   429/5xx and a full model-call cap, up to the try limit) or failed with a code from
   `contract.py`.

Every try writes an attempt record. Raw replies go there, never into the logs.
"""

import hashlib
import json
import logging
import random
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.db import transaction
from django.db.models import DateTimeField, ExpressionWrapper, F, Max, Q
from django.db.models.functions import Coalesce, Now

from modules.analysis import card_analysis, health
from modules.analysis.contract import RESULT_VERSION
from modules.analysis.failures import AUTOMATIC_RETRY_CODES, AnalysisFailure
from modules.analysis.models import AnalysisAttempt, AnalysisRun
from modules.analysis.services import is_batch_run
from modules.batches import state as batch_state
from modules.guidelines import cards
from modules.submissions import derivatives
from modules.submissions.models import Submission
from shared.model_cap import CallOrigin
from shared.storage import StorageUnavailable, StoredObjectMissing
from shared.vision import (
    ModelBudgetExceeded,
    ModelReply,
    ModelUnavailable,
    QwenAdapter,
    VisionAdapter,
)

logger = logging.getLogger(__name__)

CARD, SUMMARY = "card", "summary"


@dataclass(frozen=True)
class Claim:
    run_id: uuid.UUID
    token: uuid.UUID
    attempt_id: uuid.UUID
    attempt_number: int
    try_number: int


@dataclass
class CallResult:
    """What one of the two model calls came to: a valid reply, or a failure."""

    name: str
    status: str = "failed"  # ok, reused or failed
    data: Any = None  # the checked reply (card: (answers, mood); summary: the summary dict)
    reply: ModelReply | None = None
    failure: AnalysisFailure | None = None
    latency_ms: int | None = None
    reused: dict | None = None  # the stored half, when this call was not made again
    failed_request_id: str = ""  # the id the server sent with an error answer, if any

    @property
    def request_id(self) -> str:
        return self.reply.request_id if self.reply else self.failed_request_id

    @property
    def answered(self) -> bool:
        """The model sent an HTTP answer (valid or not)."""
        return self.reply is not None


@dataclass
class TryOutcome:
    """Everything one try learned. Built by `run_try`, written by `save_outcome`."""

    failure: AnalysisFailure | None = None
    result: dict | None = None
    run_fields: dict = field(default_factory=dict)  # provenance to store on success
    calls: dict[str, CallResult] = field(default_factory=dict)
    partial: dict | None = None  # the valid half to keep for the next try
    latency_ms: int = 0

    @property
    def succeeded(self) -> bool:
        return self.failure is None


# ---------- claim ----------


def _later(seconds: float):
    return ExpressionWrapper(Now() + timedelta(seconds=seconds), output_field=DateTimeField())


def claim_run(run_id) -> Claim | None:
    """Take a queued run for one try, or None when another worker has it or it is not ready.

    One UPDATE decides the race. It also refuses a run whose retry time has not come, so a
    stale duplicate queue message cannot skip the wait.
    """
    token = uuid.uuid4()
    with transaction.atomic():
        claimed = (
            AnalysisRun.objects.filter(pk=run_id, status=AnalysisRun.Status.QUEUED)
            .filter(Q(retry_at__isnull=True) | Q(retry_at__lte=Now()))
            .update(
                status=AnalysisRun.Status.PROCESSING,
                claim_token=token,
                claim_expires_at=_later(settings.ANALYSIS_CLAIM_TTL_SECONDS),
                try_number=F("try_number") + 1,
                started_at=Coalesce("started_at", Now()),
                retry_at=None,
            )
        )
        if not claimed:
            return None
        run = AnalysisRun.objects.get(pk=run_id)
        last = run.attempts.aggregate(last=Max("attempt_number"))["last"] or 0
        attempt = AnalysisAttempt.objects.create(
            analysis_run=run,
            attempt_number=last + 1,
            started_at=Now(),
            outcome=AnalysisAttempt.Outcome.RUNNING,
        )
    return Claim(run.pk, token, attempt.pk, last + 1, run.try_number)


# ---------- one try ----------


def _failure_for_unavailable(exc: ModelUnavailable) -> AnalysisFailure:
    if exc.kind == "connection":
        code = "model_unreachable"
    elif exc.kind == "timeout":
        code = "model_timeout"
    elif exc.kind == "busy" or (exc.kind == "http" and exc.status_code in (429, 503)):
        code = "model_busy"
    elif exc.kind == "http" and (exc.status_code or 0) >= 500:
        code = "model_error"
    else:
        code = "internal_error"
    return AnalysisFailure(code, outage=exc.outage)


def _call(name: str, request: card_analysis.CallRequest, read, adapter: VisionAdapter):
    """One model call and the check of its reply. Never raises."""
    result = CallResult(name)
    started = time.monotonic()
    try:
        result.reply = request.send(
            adapter,
            timeout=settings.VISION_MODEL_WORKER_TIMEOUT_SECONDS,
            require_stop=False,
        )
        result.data = read(result.reply)
        result.status = "ok"
    except card_analysis.AnswerCutOff as exc:
        result.failure = AnalysisFailure("model_output_too_long", [f"{name}: {exc}"])
    except card_analysis.AnswerFailed as exc:
        result.failure = AnalysisFailure("model_output_invalid", [f"{name}: {exc}"])
    except ModelBudgetExceeded:
        result.failure = AnalysisFailure("model_output_too_long", [f"{name}: prompt too long"])
    except ModelUnavailable as exc:
        result.failure = _failure_for_unavailable(exc)
        result.failure.notes.append(f"{name}: {exc.kind}")
        result.failed_request_id = exc.request_id
    except Exception as exc:
        logger.exception("Model call crashed", extra={"error_class": type(exc).__name__})
        result.failure = AnalysisFailure("internal_error", [f"{name}: {type(exc).__name__}"])
    result.latency_ms = round((time.monotonic() - started) * 1000)
    return result


def _reusable(partial: dict | None, name: str, card: dict, copy_name: str) -> dict | None:
    """The stored valid half of an earlier try, if it still fits this try."""
    if not partial or partial.get("prompt_version") != card_analysis.PROMPT_VERSION:
        return None
    if partial.get("copy") != copy_name or not isinstance(partial.get(name), dict):
        return None
    if name == CARD and [a.get("id") for a in partial[CARD].get("answers", [])] != [
        f["id"] for f in card["fields"]
    ]:
        return None
    return partial[name]


def _priority(failure: AnalysisFailure) -> int:
    """Which failure names the run when both calls failed: a cut-off reply first, then a
    broken reply, then anything that is not a plain outage, then the outage."""
    if failure.code == "model_output_too_long":
        return 0
    if failure.code == "model_output_invalid":
        return 1
    return 3 if failure.code in AUTOMATIC_RETRY_CODES else 2


def _rendered_prompt_hash(requests: list[card_analysis.CallRequest]) -> str:
    """Hash of the prompt text of both calls. The photo itself is left out."""
    texts = []
    for request in requests:
        for message in request.messages:
            content = message["content"]
            texts.append(
                content
                if isinstance(content, str)
                else "".join(part["text"] for part in content if part["type"] == "text")
            )
    return hashlib.sha256(json.dumps(texts).encode()).hexdigest()


def run_try(run: AnalysisRun, adapter: VisionAdapter) -> TryOutcome:
    """Prepare the photo, make the calls and check the replies. Never raises."""
    outcome = TryOutcome()
    started = time.monotonic()
    try:
        _run_try(run, adapter, outcome)
    except AnalysisFailure as failure:
        outcome.failure = failure
    except Exception as exc:
        logger.exception("Analysis try crashed", extra={"error_class": type(exc).__name__})
        outcome.failure = AnalysisFailure("internal_error", [type(exc).__name__])
    outcome.latency_ms = round((time.monotonic() - started) * 1000)
    return outcome


def _run_try(run: AnalysisRun, adapter: VisionAdapter, outcome: TryOutcome) -> None:
    raw_card = run.guideline_version.answer_card
    if not raw_card:
        raise AnalysisFailure("answer_card_missing")
    card = cards.normalize_card(raw_card)
    if cards.validate_card(card):
        raise AnalysisFailure("internal_error", ["the pinned answer card is invalid"])

    try:
        photo = derivatives.model_copy_for(run.submission.image_blob)
    except StoredObjectMissing:
        raise AnalysisFailure("image_missing") from None
    except StorageUnavailable:
        raise AnalysisFailure("internal_error", ["storage unavailable"]) from None

    image_url = photo.data_url()
    card_request = card_analysis.card_request(card, image_url, user_context=run.context)
    summary_request = card_analysis.summary_request(image_url, user_context=run.context)
    copy_name = derivatives.model_copy_name()
    stored = {
        name: _reusable(run.partial_results, name, card, copy_name) for name in (CARD, SUMMARY)
    }

    jobs = {}
    if stored[CARD] is None:
        jobs[CARD] = lambda: _call(
            CARD, card_request, lambda r: card_analysis.read_card_reply(card, r), adapter
        )
    if stored[SUMMARY] is None:
        jobs[SUMMARY] = lambda: _call(
            SUMMARY,
            summary_request,
            lambda r: card_analysis.read_summary_reply(summary_request, r),
            adapter,
        )
    with ThreadPoolExecutor(max_workers=max(len(jobs), 1)) as pool:
        futures = {name: pool.submit(job) for name, job in jobs.items()}
        calls = {name: future.result() for name, future in futures.items()}
    for name in (CARD, SUMMARY):
        if name not in calls:
            calls[name] = CallResult(name, status="reused", reused=stored[name])
    outcome.calls = calls

    valid = {name: c for name, c in calls.items() if c.status != "failed"}
    outcome.partial = {
        "prompt_version": card_analysis.PROMPT_VERSION,
        "copy": copy_name,
        **{name: _partial_entry(name, c) for name, c in valid.items()},
    }
    failures = [c.failure for c in calls.values() if c.failure]
    if failures:
        worst = min(failures, key=_priority)
        raise AnalysisFailure(
            worst.code,
            [note for f in failures for note in f.notes],
            outage=any(f.outage for f in failures),
        )

    answers, mood = _half(calls[CARD], CARD)
    summary = _half(calls[SUMMARY], SUMMARY)
    meta = _model_names(calls)
    outcome.result = {
        "result_version": RESULT_VERSION,
        "photo_summary": {"response_to_user": None, **summary},
        "answers": answers,
        "mood": mood,
        "file_facts": file_facts(photo.metadata, run.submission.image_blob.size_bytes),
    }
    outcome.run_fields = {
        "prompt_template_version": card_analysis.PROMPT_VERSION,
        "rendered_prompt_hash": _rendered_prompt_hash([card_request, summary_request]),
        "output_schema_version": RESULT_VERSION,
        "model_requested": meta["requested_model"],
        "model_returned": meta["returned_model"],
        "request_params": {
            "temperature": 0,
            "card_max_tokens": card_request.max_tokens,
            "summary_max_tokens": summary_request.max_tokens,
            "logprobs": card_request.logprobs,
            "timeout_seconds": settings.VISION_MODEL_WORKER_TIMEOUT_SECONDS,
            "image_max_side": settings.VISION_MODEL_IMAGE_MAX_SIDE,
            "image_jpeg_quality": settings.VISION_MODEL_IMAGE_JPEG_QUALITY,
            "prep_version": photo.info.get("prep_version", ""),
        },
        "metadata_used": {"file": photo.metadata, "prep": photo.info},
    }


FLASH_FIRED = 1  # bit 0 of the EXIF Flash code


def file_facts(metadata: dict, size_bytes: int) -> dict:
    """The facts about the original file that the result shows. Absent facts are null."""
    flash = metadata.get("flash_code")
    iso = metadata.get("iso")
    return {
        "format": metadata["format"],
        "width": metadata["width"],
        "height": metadata["height"],
        "megapixels": metadata["megapixels"],
        "size_bytes": size_bytes,
        "orientation": metadata.get("orientation"),
        "color_space": metadata.get("color_space"),
        "has_camera_data": metadata.get("has_camera_data", False),
        "focal_length_35mm": metadata.get("focal_length_35mm_equivalent_mm"),
        "f_number": metadata.get("f_number"),
        "exposure_time_seconds": metadata.get("exposure_seconds"),
        "iso": int(iso) if iso is not None else None,
        "flash": None
        if flash is None
        else ("fired" if int(flash) & FLASH_FIRED else "did_not_fire"),
    }


def _partial_entry(name: str, call: CallResult) -> dict:
    """The valid half as stored on the run, so a later try need not repeat the call."""
    if call.status == "reused":
        return call.reused
    entry = {
        "requested_model": call.reply.requested_model,
        "returned_model": call.reply.returned_model,
        "request_id": call.reply.request_id,
    }
    if name == CARD:
        answers, mood = call.data
        return {**entry, "answers": answers, "mood": mood}
    return {**entry, "summary": call.data}


def _half(call: CallResult, name: str):
    """The checked content of one call, fresh or reused."""
    if call.status == "reused":
        stored = call.reused
        return (stored["answers"], stored["mood"]) if name == CARD else stored["summary"]
    return call.data


def _model_names(calls: dict[str, CallResult]) -> dict:
    """The model that answered the card call, whether it was made now or in an earlier try."""
    call = calls[CARD]
    if call.status == "reused":
        return {k: call.reused[k] for k in ("requested_model", "returned_model")}
    return {
        "requested_model": call.reply.requested_model,
        "returned_model": call.reply.returned_model,
    }


# ---------- save ----------


def retry_wait_seconds(try_number: int) -> float:
    """Seconds before the next try, after `try_number` tries: the configured wait plus jitter."""
    waits = settings.ANALYSIS_RETRY_WAITS_SECONDS
    wait = waits[min(max(try_number, 1) - 1, len(waits) - 1)]
    return wait + random.uniform(0, settings.ANALYSIS_RETRY_JITTER_SECONDS)


def _attempt_fields(outcome: TryOutcome, kind: str) -> dict:
    calls = {
        name: {
            "status": call.status,
            "error_code": call.failure.code if call.failure else "",
            "latency_ms": call.latency_ms,
            "model_request_id": call.request_id,
        }
        for name, call in outcome.calls.items()
    }
    card, summary = outcome.calls.get(CARD), outcome.calls.get(SUMMARY)
    return {
        "outcome": kind,
        "error_code": outcome.failure.code if outcome.failure else "",
        "validation_errors": outcome.failure.notes if outcome.failure else None,
        "calls": calls,
        "latency_ms": outcome.latency_ms,
        "raw_card_reply": card.reply.content if card and card.reply else None,
        "raw_summary_reply": summary.reply.content if summary and summary.reply else None,
        "finished_at": Now(),
    }


def save_outcome(claim: Claim, outcome: TryOutcome) -> str:
    """Write the result of a try, if the claim is still held. Returns the run's new status.

    The claim token is the only thing that lets a worker write. A worker that was too
    slow, whose claim expired and whose run was recovered, finds no row to update and
    saves nothing, so a run never gets two results.
    """
    attempt_model = AnalysisAttempt.Outcome
    held = AnalysisRun.objects.filter(
        pk=claim.run_id, status=AnalysisRun.Status.PROCESSING, claim_token=claim.token
    )
    release = {"claim_token": None, "claim_expires_at": None}
    with transaction.atomic():
        if outcome.succeeded:
            changed = held.update(
                **release,
                status=AnalysisRun.Status.SUCCEEDED,
                result=outcome.result,
                partial_results=None,
                error_code="",
                finished_at=Now(),
                **outcome.run_fields,
            )
            kind, status = attempt_model.SUCCEEDED, AnalysisRun.Status.SUCCEEDED
        elif _will_retry(claim, outcome) and batch_state.cancel_requested_for_run(claim.run_id):
            # The batch was cancelled while this try ran: the run ends here instead of waiting
            # for another try. The try itself is recorded as failed, with its code.
            changed = held.update(
                **release,
                status=AnalysisRun.Status.CANCELLED,
                retry_at=None,
                sent_to_queue_at=None,
                partial_results=None,
                finished_at=Now(),
            )
            kind, status = attempt_model.FAILED, AnalysisRun.Status.CANCELLED
        elif _will_retry(claim, outcome):
            changed = held.update(
                **release,
                status=AnalysisRun.Status.QUEUED,
                retry_at=_later(retry_wait_seconds(claim.try_number)),
                sent_to_queue_at=None,
                partial_results=outcome.partial if _has_valid_half(outcome) else None,
            )
            kind, status = attempt_model.RETRY_SCHEDULED, AnalysisRun.Status.QUEUED
        else:
            changed = held.update(
                **release,
                status=AnalysisRun.Status.FAILED,
                error_code=outcome.failure.code,
                partial_results=None,
                finished_at=Now(),
            )
            kind, status = attempt_model.FAILED, AnalysisRun.Status.FAILED
        if not changed:
            logger.warning(
                "Late save refused: the claim is no longer held",
                extra={"run_id": str(claim.run_id), "attempt": claim.attempt_number},
            )
            return "claim_lost"
        AnalysisAttempt.objects.filter(pk=claim.attempt_id).update(**_attempt_fields(outcome, kind))
        if status == AnalysisRun.Status.SUCCEEDED:
            _set_primary(claim.run_id)
    health.record_try(
        answered=any(c.answered for c in outcome.calls.values()),
        outage_failed=bool(outcome.failure and outcome.failure.outage),
    )
    logger.info(
        "Analysis try finished",
        extra={
            "run_id": str(claim.run_id),
            "attempt": claim.attempt_number,
            "outcome": kind,
            "error_code": outcome.failure.code if outcome.failure else "",
            "latency_ms": outcome.latency_ms,
        },
    )
    return status


def _will_retry(claim: Claim, outcome: TryOutcome) -> bool:
    return (
        outcome.failure is not None
        and outcome.failure.code in AUTOMATIC_RETRY_CODES
        and claim.try_number < settings.ANALYSIS_MAX_TRIES
    )


def _has_valid_half(outcome: TryOutcome) -> bool:
    return outcome.partial is not None and any(name in outcome.partial for name in (CARD, SUMMARY))


def _set_primary(run_id) -> None:
    """The run that just succeeded is the submission's latest successful run, so it is primary."""
    run = AnalysisRun.objects.only("submission_id").get(pk=run_id)
    submission = Submission.objects.select_for_update().get(pk=run.submission_id)
    submission.primary_analysis_run_id = run_id
    submission.save(update_fields=["primary_analysis_run"])


# ---------- entry point ----------


def process(run_id, adapter: VisionAdapter | None = None) -> str:
    """Run one analysis try for a queued run. Returns the run's status afterwards.

    Safe to call twice for the same run: the claim lets exactly one caller proceed, and
    the other returns at once.
    """
    run = (
        AnalysisRun.objects.select_related("submission__image_blob", "guideline_version")
        .filter(pk=run_id)
        .first()
    )
    if run is None:
        return "missing"
    if run.status != AnalysisRun.Status.QUEUED:
        return run.status  # duplicate delivery, cancelled, or already finished
    if is_batch_run(run) and health.is_down():
        # The model is down: wait for the scheduler to send this photo again, no try burned.
        AnalysisRun.objects.filter(pk=run.pk, status=AnalysisRun.Status.QUEUED).update(
            sent_to_queue_at=None
        )
        return "paused"
    claim = claim_run(run_id)
    if claim is None:
        return AnalysisRun.objects.values_list("status", flat=True).get(pk=run_id)
    run.refresh_from_db()
    logger.info(
        "Analysis try started",
        extra={"run_id": str(run_id), "attempt": claim.attempt_number, "try": claim.try_number},
    )
    origin = CallOrigin.BATCH if is_batch_run(run) else CallOrigin.LIVE
    outcome = run_try(run, adapter or QwenAdapter(origin))
    return save_outcome(claim, outcome)
