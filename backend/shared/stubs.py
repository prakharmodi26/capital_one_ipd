"""Fixed fake data behind the Sprint 1 stub endpoints.

Everything here is temporary: each real endpoint replaces its slice of this
module with database-backed services. IDs are stable so the frontend can link
to them.
"""

import base64
import uuid
from datetime import UTC, datetime

DEMO_PASSWORD = "password"

USER_ID = uuid.UUID("00000000-0000-4000-8000-000000000001")
ADMIN_ID = uuid.UUID("00000000-0000-4000-8000-000000000002")
GUIDELINE_ID = uuid.UUID("00000000-0000-4000-8000-0000000000a1")
SUBMISSION_ALIGNED_ID = uuid.UUID("00000000-0000-4000-8000-0000000000b1")
SUBMISSION_REVIEW_ID = uuid.UUID("00000000-0000-4000-8000-0000000000b2")
SUBMISSION_FAILED_ID = uuid.UUID("00000000-0000-4000-8000-0000000000b3")
SUBMISSION_PROCESSING_ID = uuid.UUID("00000000-0000-4000-8000-0000000000b4")
RUN_ALIGNED_ID = uuid.UUID("00000000-0000-4000-8000-0000000000c1")
RUN_REVIEW_ID = uuid.UUID("00000000-0000-4000-8000-0000000000c2")
RUN_FAILED_ID = uuid.UUID("00000000-0000-4000-8000-0000000000c3")
RUN_PROCESSING_ID = uuid.UUID("00000000-0000-4000-8000-0000000000c4")
MISSING_ID = uuid.UUID("00000000-0000-4000-8000-ffffffffffff")

# A valid 1x1 PNG, served as the stub "original image".
PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _t(day, hour=12, minute=0):
    return datetime(2026, 10, day, hour, minute, tzinfo=UTC)


USERS = [
    {
        "id": USER_ID,
        "email": "user@example.com",
        "username": "demo_user",
        "role": "user",
        "status": "active",
        "created_at": _t(1),
        "deactivated_at": None,
    },
    {
        "id": ADMIN_ID,
        "email": "admin@example.com",
        "username": "demo_admin",
        "role": "admin",
        "status": "active",
        "created_at": _t(1),
        "deactivated_at": None,
    },
]

GUIDELINE = {
    "id": GUIDELINE_ID,
    "sequence": 1,
    "markdown": "# Brand photography\n\n## Lighting\nPrefer bright, natural light.\n",
    "contract_version": "1",
    "content_hash": "0" * 64,
    "created_by": "demo_admin",
    "created_at": _t(2),
    "is_active": True,
}


def _characteristics(lighting, color, focal, framing):
    explanations = {
        "pass": "Meets the guideline.",
        "fail": "Does not meet the guideline.",
        "not_applicable": "This rule does not apply to the photo.",
        "uncertain": "Evidence is unclear; a human should review.",
    }
    names = ("lighting", "color_balance", "focal_point", "framing")
    return [
        {"name": n, "assessment": a, "explanation": explanations[a], "evidence": []}
        for n, a in zip(names, (lighting, color, focal, framing), strict=True)
    ]


def _run(run_id, submission_id, status, **extra):
    base = {
        "id": run_id,
        "submission_id": submission_id,
        "status": status,
        "guideline_version_id": GUIDELINE_ID,
        "model_requested": "qwen3-vl",
        "prompt_template_version": "1",
        "output_schema_version": "1",
        "decision_policy_version": "1",
        "result": None,
        "computed_verdict": None,
        "effective_verdict": None,
        "version": 1,
        "created_at": _t(3),
        "started_at": _t(3, 12, 1),
        "finished_at": None,
        "error_category": None,
    }
    base.update(extra)
    return base


RUNS = [
    _run(
        RUN_ALIGNED_ID,
        SUBMISSION_ALIGNED_ID,
        "succeeded",
        result={
            "summary": "Bright, well-framed photo.",
            "characteristics": _characteristics("pass", "pass", "pass", "pass"),
        },
        computed_verdict="aligned",
        effective_verdict="aligned",
        finished_at=_t(3, 12, 2),
    ),
    _run(
        RUN_REVIEW_ID,
        SUBMISSION_REVIEW_ID,
        "succeeded",
        result={
            "summary": "Focal point is unclear.",
            "characteristics": _characteristics("pass", "pass", "uncertain", "pass"),
        },
        computed_verdict="needs_review",
        effective_verdict="needs_review",
        finished_at=_t(3, 12, 2),
    ),
    _run(
        RUN_FAILED_ID,
        SUBMISSION_FAILED_ID,
        "failed",
        error_category="model_unavailable",
        finished_at=_t(3, 12, 2),
    ),
    _run(RUN_PROCESSING_ID, SUBMISSION_PROCESSING_ID, "processing"),
]


def _submission(sub_id, run, filename):
    return {
        "id": sub_id,
        "source": "live",
        "batch_id": None,
        "original_filename": filename,
        "uploaded_by": "demo_user",
        "primary_run_id": run["id"] if run["status"] == "succeeded" else None,
        "latest_run_id": run["id"],
        "status": run["status"],
        "effective_verdict": run["effective_verdict"],
        "version": 1,
        "created_at": _t(3),
    }


SUBMISSIONS = [
    _submission(SUBMISSION_ALIGNED_ID, RUNS[0], "harbor.png"),
    _submission(SUBMISSION_REVIEW_ID, RUNS[1], "storefront.png"),
    _submission(SUBMISSION_FAILED_ID, RUNS[2], "broken.png"),
    _submission(SUBMISSION_PROCESSING_ID, RUNS[3], "new_upload.png"),
]
