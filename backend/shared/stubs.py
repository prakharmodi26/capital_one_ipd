"""Fixed fake data behind the stub endpoints.

Everything here is temporary: each real endpoint replaces its slice of this module with
database-backed services. IDs are stable so the frontend can link to them. The shapes are the
final contract (`docs/API_CONTRACT.md`); only the data is fake. The criteria are the ones of
`prototype/samples/sample-card-v3.json`.

Ownership: every record made by `demo_user` counts as owned by whoever is signed in (see
`can_act_on`), so a regular user can try every action. Records made by `teammate` are not
theirs: only an admin may act on them, which lets the frontend see the 403 path too.
"""

import base64
import functools
import io
import uuid
from datetime import UTC, datetime, timedelta

from modules.analysis.contract import FAILURES, MAX_TRIES, RESULT_VERSION
from modules.batches.serializers import REJECTIONS
from modules.guidelines import cards

DEMO_USER_ID = uuid.UUID("00000000-0000-4000-8000-0000000000e1")
TEAMMATE_ID = uuid.UUID("00000000-0000-4000-8000-0000000000e2")
DEMO_USER = {"id": DEMO_USER_ID, "username": "demo_user"}
TEAMMATE = {"id": TEAMMATE_ID, "username": "teammate"}

GUIDELINE_ID = uuid.UUID("00000000-0000-4000-8000-0000000000a1")
GUIDELINE_SEQUENCE = 3
MISSING_ID = uuid.UUID("00000000-0000-4000-8000-ffffffffffff")


def _id(kind, number):
    """A readable stable UUID: kind 0xb submissions, 0xc runs, 0xd batches, 0xf batch photos."""
    return uuid.UUID(f"00000000-0000-4000-8000-{(kind << 20) + number:012x}")


SUBMISSION_SUCCEEDED_ID = uuid.UUID("00000000-0000-4000-8000-0000000000b1")
SUBMISSION_CONTEXT_ID = uuid.UUID("00000000-0000-4000-8000-0000000000b2")
SUBMISSION_FAILED_ID = uuid.UUID("00000000-0000-4000-8000-0000000000b3")
SUBMISSION_PROCESSING_ID = uuid.UUID("00000000-0000-4000-8000-0000000000b4")
SUBMISSION_RETRY_WAIT_ID = uuid.UUID("00000000-0000-4000-8000-0000000000b5")
SUBMISSION_OTHER_FAILED_ID = uuid.UUID("00000000-0000-4000-8000-0000000000b6")
SUBMISSION_TOO_LONG_ID = uuid.UUID("00000000-0000-4000-8000-0000000000b7")
RUN_SUCCEEDED_ID = uuid.UUID("00000000-0000-4000-8000-0000000000c1")
RUN_CONTEXT_ID = uuid.UUID("00000000-0000-4000-8000-0000000000c2")
RUN_FAILED_ID = uuid.UUID("00000000-0000-4000-8000-0000000000c3")
RUN_PROCESSING_ID = uuid.UUID("00000000-0000-4000-8000-0000000000c4")
RUN_RETRY_WAIT_ID = uuid.UUID("00000000-0000-4000-8000-0000000000c5")
RUN_OTHER_FAILED_ID = uuid.UUID("00000000-0000-4000-8000-0000000000c6")
RUN_TOO_LONG_ID = uuid.UUID("00000000-0000-4000-8000-0000000000c7")

BATCH_DRAFT_ID = _id(0xD, 1)
BATCH_EMPTY_ID = _id(0xD, 2)
BATCH_PROCESSING_ID = _id(0xD, 3)
BATCH_COMPLETED_ID = _id(0xD, 4)
BATCH_ALL_DONE_ID = _id(0xD, 5)

BATCH_CONTEXT = "Spring campaign photos for the branch refresh."
RESPONSE_TO_USER = (
    "The light looks bright and even, which fits a spring campaign. "
    "I can only judge what is visible in the photo."
)

# A valid 1x1 PNG, served as the stub "original image".
PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)

# (id, name, weight, must_pass) of sample-card-v3.json
CARD_CRITERIA = [
    ("real_and_true_feel", "Real and true feel", "high", True),
    ("bright_readable_lighting", "Bright, readable lighting", "high", True),
    ("preserve_highlight_detail", "Preserve highlight detail", "medium", False),
    ("live_event_lighting_exception", "Live event lighting exception", "medium", False),
    ("balanced_composition", "Balanced composition", "medium", False),
    ("clear_focal_point", "Clear focal point", "high", True),
    ("eye_level_perspective", "Eye-level perspective", "medium", False),
    ("wide_angle_acceptable", "Wide-angle acceptable", "low", False),
    ("aerial_photo_orientation", "Aerial photo orientation", "medium", False),
    ("crisp_subject_detail", "Crisp subject detail", "high", True),
    ("plain_background_acceptable", "Plain background acceptable", "low", False),
    ("open_bright_airy_settings", "Open, bright, airy settings", "medium", False),
    ("authentic_still_life", "Authentic still-life", "medium", False),
    ("environment_views_time_place", "Environment views time and place", "low", False),
    ("physical_coherence", "Physical coherence", "medium", False),
    (
        "believable_expressions_actions",
        "Believable expressions, actions, interactions",
        "high",
        True,
    ),
    ("genuine_personal_detail", "Genuine personal detail", "low", False),
    ("human_moments_over_device_staring", "Human moments over device staring", "medium", False),
    ("product_presentation", "Product presentation", "high", True),
    ("natural_shape_accents", "Natural shape accents", "low", False),
    ("brand_palette_compatibility", "Brand palette compatibility", "high", True),
    ("color_hierarchy_dimension_harmony", "Color hierarchy, dimension, harmony", "high", True),
    ("preserve_surface_detail", "Preserve surface detail", "high", True),
    ("no_illustration_overlay", "No illustration overlay", "high", True),
]
MOOD_AXES = [
    ("authentic_vs_artificial", "authentic", "artificial"),
    ("natural_vs_unnatural", "natural", "unnatural"),
    ("vibrant_vs_dull", "vibrant", "dull"),
    ("cinematic_vs_flat", "cinematic", "flat"),
    ("grounded_vs_contrived", "grounded", "contrived"),
    ("believable_vs_exaggerated", "believable", "exaggerated"),
    ("personal_vs_generic", "personal", "generic"),
    ("human_moment_vs_device_staring", "human_moment", "device_staring"),
]
_ANSWER_CYCLE = ["100", "75", "100", "50", "100", "not_applicable", "75", "100", "cannot_assess"]
_MOOD_CYCLE = ["present", "present", "absent", "cannot_tell"]


def _t(day, hour=12, minute=0, second=0):
    return datetime(2026, 10, day, hour, minute, second, tzinfo=UTC)


def can_act_on(user, owner):
    """Who may retry a photo or run a batch: its owner or an admin (`demo_user` owns for all)."""
    return user.is_admin or owner["id"] in (DEMO_USER_ID, user.pk)


def failure_fields(code):
    failure = FAILURES[code]
    return {"error_code": code, "error_message": failure.message, "can_retry": failure.can_retry}


NO_FAILURE = {"error_code": None, "error_message": None, "can_retry": None}


def _answers(*, with_probabilities=True):
    answers = []
    for index, (criterion_id, name, weight, must_pass) in enumerate(CARD_CRITERIA):
        answer = _ANSWER_CYCLE[index % len(_ANSWER_CYCLE)]
        chosen = 0.9 - 0.01 * (index % 5)
        other = round((1 - chosen) / (len(cards.SCORE5_ANSWERS) - 1), 4)
        probabilities = {
            a: (round(chosen, 4) if a == answer else other) for a in cards.SCORE5_ANSWERS
        }
        answers.append(
            {
                "id": criterion_id,
                "name": name,
                "weight": weight,
                "must_pass": must_pass,
                "answer": answer,
                "score": int(answer) if answer.isdigit() else None,
                "confidence": round(chosen, 4) if with_probabilities else None,
                "score_probabilities": probabilities if with_probabilities else None,
                "evidence": f"Fake evidence sentence for {name.lower()}.",
            }
        )
    return answers


def _result(*, context=None, with_probabilities=True):
    return {
        "result_version": RESULT_VERSION,
        "photo_summary": {
            "content_description": "A sunlit street corner with a small shop and two people.",
            "vibe_and_mood": "Warm and calm, with a relaxed everyday feel.",
            "sentiment": {"label": "positive", "analysis": "The scene reads as welcoming."},
            "mood_words": ["warm", "calm", "everyday"],
            "response_to_user": RESPONSE_TO_USER if context else None,
        },
        "answers": _answers(with_probabilities=with_probabilities),
        "mood": [
            {
                "id": axis_id,
                "positive_word": positive,
                "opposite_word": opposite,
                "answer": _MOOD_CYCLE[index % len(_MOOD_CYCLE)],
            }
            for index, (axis_id, positive, opposite) in enumerate(MOOD_AXES)
        ],
        "file_facts": {
            "format": "JPEG",
            "width": 4032,
            "height": 3024,
            "megapixels": 12.2,
            "size_bytes": 3_482_113,
            "orientation": 1,
            "color_space": "sRGB",
            "has_camera_data": True,
            "focal_length_35mm": 26.0,
            "f_number": 1.8,
            "exposure_time_seconds": 0.008,
            "iso": 64,
            "flash": None,
        },
    }


def _provenance(*, returned=True):
    return {
        "guideline_version_id": GUIDELINE_ID,
        "guideline_sequence": GUIDELINE_SEQUENCE,
        "guideline_content_hash": "9f2c" * 16,
        "answer_card_version": "card-meta-2",
        "prompt_template_version": "card-answer-1",
        "output_schema_version": "result-1",
        "image_prep_version": "prep-1",
        "measurement_pack_version": None,
        "model_requested": "qwen3-vl-32b",
        "model_returned": "qwen3-vl-32b" if returned else None,
        "request_params": {"temperature": 0, "logprobs": True},
    }


LIVE_CREATED = _t(3)  # every live upload and its run
CLAIM_DELAY = timedelta(seconds=5)  # from queued to claimed
TRY_TIME = timedelta(seconds=32)
RETRY_WAITS = [timedelta(seconds=10), timedelta(seconds=30)]  # before tries 2 and 3 (ADR 0011)
TRANSIENT_CODES = {"model_unreachable", "model_timeout", "model_busy", "model_error"}


def _try_started(run_started, number):
    """Try `number` starts once every earlier try has run and waited to retry."""
    return run_started + sum(RETRY_WAITS[: number - 1], TRY_TIME * (number - 1))


def _run(run_id, submission_id, status, *, created=LIVE_CREATED, tries=1, context=None, **extra):
    """A run in the final contract shape. `extra` overrides any field."""
    base = {
        "id": run_id,
        "submission_id": submission_id,
        "context": context,
        "status": status,
        "try_count": tries,
        "max_tries": MAX_TRIES,
        "retry_at": None,
        **NO_FAILURE,
        "created_at": created,
        "started_at": created + CLAIM_DELAY,
        "finished_at": None,
        "provenance": _provenance(returned=status == "succeeded"),
        "result": None,
        "measurements": None,
        "version": 1,
    }
    if status in ("succeeded", "failed", "cancelled"):
        base["finished_at"] = _try_started(base["started_at"], tries) + TRY_TIME
    base.update(extra)
    return base


def _submission(sub_id, run, filename, *, owner=DEMO_USER, batch_id=None, created=LIVE_CREATED):
    """A submission whose run fields mirror its latest run. `run=None` is a draft-batch photo."""
    return {
        "id": sub_id,
        "source": "batch" if batch_id else "live",
        "batch_id": batch_id,
        "original_filename": filename,
        "uploaded_by": owner,
        "primary_run_id": run["id"] if run and run["status"] == "succeeded" else None,
        "latest_run_id": run["id"] if run else None,
        "status": run["status"] if run else None,
        "error_code": run["error_code"] if run else None,
        "error_message": run["error_message"] if run else None,
        "can_retry": run["can_retry"] if run else None,
        "version": 1,
        "created_at": created,
    }


RUNS = [
    _run(
        RUN_SUCCEEDED_ID,
        SUBMISSION_SUCCEEDED_ID,
        "succeeded",
        result=_result(),
    ),
    _run(
        RUN_CONTEXT_ID,
        SUBMISSION_CONTEXT_ID,
        "succeeded",
        context="Is the lighting bright enough for a spring campaign?",
        result=_result(
            context="Is the lighting bright enough for a spring campaign?",
            with_probabilities=False,
        ),
    ),
    _run(
        RUN_FAILED_ID,
        SUBMISSION_FAILED_ID,
        "failed",
        tries=MAX_TRIES,
        **failure_fields("model_busy"),
    ),
    _run(RUN_PROCESSING_ID, SUBMISSION_PROCESSING_ID, "processing", finished_at=None),
    _run(
        RUN_RETRY_WAIT_ID,
        SUBMISSION_RETRY_WAIT_ID,
        "queued",
        retry_at=LIVE_CREATED + CLAIM_DELAY + TRY_TIME + RETRY_WAITS[0],
    ),
    _run(
        RUN_OTHER_FAILED_ID,
        SUBMISSION_OTHER_FAILED_ID,
        "failed",
        tries=1,
        **failure_fields("model_output_invalid"),
    ),
    _run(
        RUN_TOO_LONG_ID,
        SUBMISSION_TOO_LONG_ID,
        "failed",
        tries=1,
        **failure_fields("model_output_too_long"),
    ),
]

_LIVE_FILES = [
    (SUBMISSION_SUCCEEDED_ID, "harbor.png", DEMO_USER),
    (SUBMISSION_CONTEXT_ID, "storefront.png", DEMO_USER),
    (SUBMISSION_FAILED_ID, "broken.png", DEMO_USER),
    (SUBMISSION_PROCESSING_ID, "new_upload.png", DEMO_USER),
    (SUBMISSION_RETRY_WAIT_ID, "retrying.png", DEMO_USER),
    (SUBMISSION_OTHER_FAILED_ID, "teammate_photo.png", TEAMMATE),
    (SUBMISSION_TOO_LONG_ID, "cut_off.png", DEMO_USER),
]
SUBMISSIONS = [
    _submission(
        sub_id, next(r for r in RUNS if r["submission_id"] == sub_id), filename, owner=owner
    )
    for sub_id, filename, owner in _LIVE_FILES
]


# --- batches ------------------------------------------------------------------

# Each batch is created, filled, then started START_DELAY later; its runs are made at start.
BATCH_CREATED = {
    BATCH_DRAFT_ID: _t(4, 9, 30),
    BATCH_EMPTY_ID: _t(4, 9, 20),
    BATCH_PROCESSING_ID: _t(4, 9),
    BATCH_ALL_DONE_ID: _t(3, 9),
    BATCH_COMPLETED_ID: _t(2, 9),
}
START_DELAY = timedelta(minutes=30)


def _uploaded(batch_id, number):
    """Photos are numbered by tens per batch; photo n arrives n % 10 minutes after creation."""
    return BATCH_CREATED[batch_id] + timedelta(minutes=number % 10)


def _rejected(batch_id, number, filename, code, owner):
    return {
        "id": _id(0xF, number),
        "filename": filename,
        "size_bytes": 2048,
        "state": "rejected",
        "rejection_code": code,
        "rejection_message": REJECTIONS[code],
        "submission_id": None,
        "run_id": None,
        "status": None,
        "retry_at": None,
        **NO_FAILURE,
        "uploaded_by": owner,
        "created_at": _uploaded(batch_id, number),
    }


def _accepted(batch_id, number, status, *, failure=None, owner=DEMO_USER, started=True):
    """One accepted batch photo: its submission and (once started) its run join the stub lists."""
    filename = f"batch_photo_{number:02d}.jpg"
    submission_id = _id(0xB, number)
    uploaded = _uploaded(batch_id, number)
    run = None
    if started:
        extra = failure_fields(failure) if failure else {}
        tries = MAX_TRIES if failure in TRANSIENT_CODES else 1
        if status == "queued":
            extra["started_at"] = None
            tries = 0
        run = _run(
            _id(0xC, number),
            submission_id,
            status,
            created=BATCH_CREATED[batch_id] + START_DELAY,
            tries=tries,
            context=BATCH_CONTEXT,
            result=_result(context=BATCH_CONTEXT) if status == "succeeded" else None,
            **extra,
        )
        RUNS.append(run)
    SUBMISSIONS.append(
        _submission(submission_id, run, filename, owner=owner, batch_id=batch_id, created=uploaded)
    )
    return {
        "id": _id(0xF, number),
        "filename": filename,
        "size_bytes": 3_482_113,
        "state": "accepted",
        "rejection_code": None,
        "rejection_message": None,
        "submission_id": submission_id,
        "run_id": run["id"] if run else None,
        "status": status if run else None,
        "retry_at": None,
        "error_code": run["error_code"] if run else None,
        "error_message": run["error_message"] if run else None,
        "can_retry": run["can_retry"] if run else None,
        "uploaded_by": owner,
        "created_at": uploaded,
    }


def _progress(photos):
    counts = {s: 0 for s in ("queued", "processing", "succeeded", "failed", "cancelled")}
    for photo in photos:
        if photo["status"] in counts:
            counts[photo["status"]] += 1
    rejected = sum(1 for p in photos if p["state"] == "rejected")
    return {
        "total": len(photos),
        "accepted": len(photos) - rejected,
        "rejected": rejected,
        **counts,
    }


def _batch(batch_id, name, status, photos, *, owner=DEMO_USER, **extra):
    started = status != "draft"
    created = BATCH_CREATED[batch_id]
    run_ids = {p["run_id"] for p in photos}
    finished = [r["finished_at"] for r in RUNS if r["id"] in run_ids]
    base = {
        "id": batch_id,
        "name": name,
        "status": status,
        "context": BATCH_CONTEXT if started else None,
        "created_by": owner,
        "created_at": created,
        "started_at": created + START_DELAY if started else None,
        "finished_at": max(finished) if status == "completed" else None,
        "guideline_version_id": GUIDELINE_ID if started else None,
        "guideline_sequence": GUIDELINE_SEQUENCE if started else None,
        "waiting_for_model": False,
        "progress": _progress(photos),
    }
    base.update(extra)
    return base


_DRAFT_PHOTOS = [
    _accepted(BATCH_DRAFT_ID, 1, None, started=False),
    _accepted(BATCH_DRAFT_ID, 2, None, started=False),
    _rejected(BATCH_DRAFT_ID, 3, "notes.pdf", "unsupported_type", DEMO_USER),
]
_PROCESSING_PHOTOS = [
    _accepted(BATCH_PROCESSING_ID, 11, "succeeded"),
    _accepted(BATCH_PROCESSING_ID, 12, "succeeded"),
    _accepted(BATCH_PROCESSING_ID, 13, "succeeded"),
    _accepted(BATCH_PROCESSING_ID, 14, "processing"),
    _accepted(BATCH_PROCESSING_ID, 15, "queued"),
    _accepted(BATCH_PROCESSING_ID, 16, "failed", failure="model_busy"),
]
_COMPLETED_PHOTOS = [
    _accepted(BATCH_COMPLETED_ID, 21, "succeeded", owner=TEAMMATE),
    _accepted(BATCH_COMPLETED_ID, 22, "succeeded", owner=TEAMMATE),
    _accepted(BATCH_COMPLETED_ID, 23, "failed", failure="model_busy", owner=TEAMMATE),
    _accepted(BATCH_COMPLETED_ID, 24, "failed", failure="model_output_too_long", owner=TEAMMATE),
    _accepted(BATCH_COMPLETED_ID, 25, "cancelled", owner=TEAMMATE),
]

_ALL_DONE_PHOTOS = [
    _accepted(BATCH_ALL_DONE_ID, 31, "succeeded"),
    _accepted(BATCH_ALL_DONE_ID, 32, "succeeded"),
]

BATCH_PHOTOS = {
    BATCH_DRAFT_ID: _DRAFT_PHOTOS,
    BATCH_EMPTY_ID: [],
    BATCH_PROCESSING_ID: _PROCESSING_PHOTOS,
    BATCH_COMPLETED_ID: _COMPLETED_PHOTOS,
    BATCH_ALL_DONE_ID: _ALL_DONE_PHOTOS,
}
BATCHES = [  # newest first
    _batch(BATCH_DRAFT_ID, "Draft with photos", "draft", _DRAFT_PHOTOS),
    _batch(BATCH_EMPTY_ID, "Empty draft", "draft", []),
    _batch(
        BATCH_PROCESSING_ID,
        "Spring campaign",
        "processing",
        _PROCESSING_PHOTOS,
        waiting_for_model=True,
    ),
    _batch(BATCH_ALL_DONE_ID, "Winter set", "completed", _ALL_DONE_PHOTOS),
    _batch(BATCH_COMPLETED_ID, "Autumn shoot", "completed", _COMPLETED_PHOTOS, owner=TEAMMATE),
]


def _attempts(run):
    """The tries behind a run. Every try but the last was a transient failure that re-queued."""
    transient = run["error_code"] or "model_timeout"
    attempts = []
    for number in range(1, run["try_count"] + 1):
        started = _try_started(run["started_at"], number)
        last = number == run["try_count"]
        outcome, code, replied = "retry_scheduled", transient, False
        if last and run["status"] == "succeeded":
            outcome, code, replied = "succeeded", None, True
        elif last and run["status"] == "failed":
            outcome, code = "failed", run["error_code"]
            replied = code in ("model_output_invalid", "model_output_too_long")
        elif last and run["status"] == "processing":
            outcome, code = "running", None
        raw_card = {
            "succeeded": '{"fields": {"real_and_true_feel": {"score": "100"}}, "mood": {}}',
            "model_output_invalid": "I cannot answer in the requested format.",
            "model_output_too_long": '{"fields": {"real_and_true_feel": {"score": "100", "evid',
        }.get(code or "succeeded")
        attempts.append(
            {
                "attempt_number": number,
                "started_at": started,
                "finished_at": None if outcome == "running" else started + TRY_TIME,
                "latency_ms": None
                if outcome == "running"
                else TRY_TIME // timedelta(milliseconds=1),
                "outcome": outcome,
                "error_code": code,
                "model_request_id": f"stub-request-{run['id'].hex[-6:]}-{number}"
                if replied
                else None,
                "raw_responses": {
                    "card": raw_card if replied else None,
                    "summary": '{"content_description": "A sunlit street corner."}'
                    if replied
                    else None,
                },
            }
        )
    return attempts


ATTEMPTS = {run["id"]: _attempts(run) for run in RUNS}


@functools.cache
def thumbnail_bytes():
    """A small valid JPEG, served as the stub display thumbnail."""
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (320, 240), (122, 150, 172)).save(buffer, "JPEG", quality=80)
    return buffer.getvalue()
