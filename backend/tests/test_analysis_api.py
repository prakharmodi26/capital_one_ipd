"""The run detail, status, attempts and retry endpoints, the upload context and the thumbnail,
on stored rows (the fixed stub data is gone)."""

import io
import uuid

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from PIL import Image

from modules.accounts.models import User
from modules.analysis import card_analysis, pipeline
from modules.analysis.contract import FAILURES
from modules.analysis.models import AnalysisRun
from modules.audit.models import AuditEvent
from modules.guidelines.models import ActiveGuideline
from modules.submissions.models import Submission
from shared.storage import MemoryStorage
from shared.vision import ModelUnavailable
from tests.analysis_helpers import (
    FIRST,
    KINDS,
    RESPONSE,
    RULE_IDS,
    SECOND,
    SUMMARY,
    SUMMARY_KEY,
    FakeModel,
    make_run,
    png_bytes,
    reply,
)
from tests.test_api_basics import login

API = "/api/v1"
pytestmark = pytest.mark.django_db
PASSWORD = "pw-12345-xyz"


@pytest.fixture
def uploader():
    make_run()  # makes the uploader account
    return login("uploader@example.com", PASSWORD)[0]


@pytest.fixture
def other():
    User.objects.create_user("other@example.com", "other", PASSWORD, role="user")
    return login("other@example.com", PASSWORD)[0]


@pytest.fixture
def admin():
    User.objects.create_user("boss@example.com", "boss", PASSWORD, role="admin")
    return login("boss@example.com", PASSWORD)[0]


def succeeded_run(**kwargs):
    run = make_run(**kwargs)
    assert pipeline.process(run.pk, FakeModel()) == "succeeded"
    return AnalysisRun.objects.get(pk=run.pk)


def failed_run(card_reply):
    run, model = make_run(), FakeModel()
    model.card.append(card_reply)
    assert pipeline.process(run.pk, model) == "failed"
    return AnalysisRun.objects.get(pk=run.pk)


def get(client, path):
    return client.get(f"{API}{path}")


def data(response):
    assert response.status_code == 200, response.content
    return response.json()["data"]


# ---------- run detail ----------


def test_a_succeeded_run_is_read_in_the_contract_shape(uploader):
    run = succeeded_run(context="Is it bright enough?")
    detail = data(get(uploader, f"/analysis-runs/{run.pk}"))
    assert detail["id"] == str(run.pk)
    assert detail["submission_id"] == str(run.submission_id)
    assert detail["context"] == "Is it bright enough?"
    assert (detail["status"], detail["try_count"], detail["max_tries"]) == ("succeeded", 1, 3)
    assert detail["error_code"] is None and detail["error_message"] is None
    assert detail["can_retry"] is None and detail["retry_at"] is None
    assert detail["started_at"] and detail["finished_at"]
    assert detail["measurements"] is None
    assert not {key for key in detail if "verdict" in key}

    assert detail["older_result"] is None
    assert "brand_score" not in detail
    result = detail["result"]
    assert set(result) == {"result_version", "photo_summary", "answers", "file_facts"}
    assert result["result_version"] == "result-2"
    assert result["photo_summary"] == {**SUMMARY, "response_to_user": RESPONSE}
    assert [a["id"] for a in result["answers"]] == RULE_IDS
    assert set(result["answers"][0]) == {
        "id",
        "name",
        "applies_to",
        "level",
        "justification",
        "decided_by",
    }
    assert result["answers"][0]["level"] == "meets"
    facts = result["file_facts"]
    assert (facts["format"], facts["width"], facts["height"]) == ("PNG", 64, 48)
    assert facts["size_bytes"] == run.submission.image_blob.size_bytes


def test_the_provenance_pins_the_guideline_card_prompt_and_model(uploader):
    run = succeeded_run()
    provenance = data(get(uploader, f"/analysis-runs/{run.pk}"))["provenance"]
    guideline = run.guideline_version
    assert provenance["guideline_version_id"] == str(guideline.pk)
    assert provenance["guideline_sequence"] == guideline.sequence
    assert provenance["guideline_content_hash"] == guideline.content_hash
    assert provenance["answer_card_version"] == guideline.answer_card["card_version"]
    assert provenance["prompt_template_version"] == card_analysis.PROMPT_VERSION
    assert provenance["output_schema_version"] == "result-2"
    assert provenance["image_prep_version"] == "prep-1"
    assert provenance["measurement_pack_version"] is None
    assert provenance["model_requested"] == "fake-model"
    assert provenance["model_returned"] == "fake-model-returned"
    assert provenance["request_params"]["temperature"] == 0


def test_no_context_means_a_null_context(uploader):
    detail = data(get(uploader, f"/analysis-runs/{succeeded_run().pk}"))
    assert detail["context"] is None


OLDER_RESULT = {
    "result_version": "result-1",
    "photo_summary": {"content_description": "A person by a window."},
    "answers": [
        {
            "id": "natural_light",
            "name": "Natural light",
            "weight": "high",
            "must_pass": True,
            "answer": "75",
            "score": 75,
            "confidence": 0.91,
            "score_probabilities": {"75": 0.91},
            "evidence": "Soft daylight.",
        }
    ],
    "mood": [
        {"id": "calm", "positive_word": "calm", "opposite_word": "tense", "answer": "present"}
    ],
    "file_facts": {},
}


def test_an_older_result_is_read_plainly_and_never_rewritten(uploader):
    run = succeeded_run()
    AnalysisRun.objects.filter(pk=run.pk).update(result=OLDER_RESULT)
    detail = data(get(uploader, f"/analysis-runs/{run.pk}"))
    assert detail["result"] is None
    assert detail["older_result"] == {
        "result_version": "result-1",
        "answers": [
            {
                "id": "natural_light",
                "name": "Natural light",
                "answer": "75",
                "evidence": "Soft daylight.",
            }
        ],
        "file_facts": None,
    }
    assert AnalysisRun.objects.get(pk=run.pk).result == OLDER_RESULT


def test_a_queued_run_has_no_result_and_shows_what_the_next_try_will_use(uploader):
    run = make_run()
    detail = data(get(uploader, f"/analysis-runs/{run.pk}"))
    assert (detail["status"], detail["try_count"]) == ("queued", 0)
    assert detail["result"] is None and detail["started_at"] is None
    assert detail["provenance"]["prompt_template_version"] == card_analysis.PROMPT_VERSION
    assert detail["provenance"]["model_returned"] is None
    assert detail["provenance"]["image_prep_version"] is None


def test_a_failed_run_carries_the_fixed_message_of_its_code(uploader):
    run = failed_run(reply('{"bright_natural', finish_reason="length"))
    detail = data(get(uploader, f"/analysis-runs/{run.pk}"))
    assert detail["status"] == "failed" and detail["result"] is None
    assert detail["error_code"] == "model_output_too_long"
    assert detail["error_message"] == FAILURES["model_output_too_long"].message
    assert detail["can_retry"] is False


def test_a_stored_unknown_error_code_reads_as_an_internal_error(uploader):
    run = failed_run(ModelUnavailable("http", 400))
    AnalysisRun.objects.filter(pk=run.pk).update(error_code="from_a_newer_build")
    detail = data(get(uploader, f"/analysis-runs/{run.pk}"))
    assert detail["error_code"] == "internal_error"
    assert detail["error_message"] == FAILURES["internal_error"].message


def test_a_run_waiting_to_retry_is_queued_with_a_retry_time(uploader):
    run, model = make_run(), FakeModel()
    model.card.append(ModelUnavailable("http", 503))
    assert pipeline.process(run.pk, model) == "queued"
    detail = data(get(uploader, f"/analysis-runs/{run.pk}"))
    assert (detail["status"], detail["try_count"], detail["max_tries"]) == ("queued", 1, 3)
    assert detail["retry_at"] is not None
    assert detail["error_code"] is None and detail["can_retry"] is None  # not failed yet


def test_everyone_signed_in_can_read_every_run_but_nobody_else(uploader, other):
    run = succeeded_run()
    assert data(get(other, f"/analysis-runs/{run.pk}"))["id"] == str(run.pk)
    for path in ("", "/status", "/attempts"):
        assert Client().get(f"{API}/analysis-runs/{run.pk}{path}").status_code == 401


def test_an_unknown_run_is_404_on_every_read(uploader):
    for path in ("", "/status", "/attempts"):
        response = get(uploader, f"/analysis-runs/{uuid.uuid4()}{path}")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "NOT_FOUND"


# ---------- status ----------


def test_the_status_is_light_and_has_no_queue_position(uploader):
    run = succeeded_run()
    status = data(get(uploader, f"/analysis-runs/{run.pk}/status"))
    assert set(status) == {
        "id",
        "status",
        "try_count",
        "max_tries",
        "retry_at",
        "error_code",
        "error_message",
        "can_retry",
        "created_at",
        "started_at",
        "finished_at",
    }
    assert status["id"] == str(run.pk) and status["status"] == "succeeded"


def test_the_status_follows_the_run_from_queued_to_failed(uploader):
    run, model = make_run(), FakeModel()
    assert data(get(uploader, f"/analysis-runs/{run.pk}/status"))["status"] == "queued"
    model.card.append(ModelUnavailable("http", 400))
    pipeline.process(run.pk, model)
    status = data(get(uploader, f"/analysis-runs/{run.pk}/status"))
    assert status["status"] == "failed" and status["error_code"] == "internal_error"
    assert status["can_retry"] is True and status["finished_at"] is not None


# ---------- attempts ----------


def two_attempt_run():
    """A run whose first try broke (the first rule's call 503, the rest fine) and second
    succeeded."""
    run, model = make_run(), FakeModel()
    model.card.append(ModelUnavailable("http", 503, request_id="req-503"))
    assert pipeline.process(run.pk, model) == "queued"
    AnalysisRun.objects.filter(pk=run.pk).update(retry_at=None)
    assert pipeline.process(run.pk, model) == "succeeded"
    return AnalysisRun.objects.get(pk=run.pk)


def test_attempts_are_listed_oldest_first_with_their_outcome(uploader):
    run = two_attempt_run()
    response = get(uploader, f"/analysis-runs/{run.pk}/attempts")
    attempts = data(response)
    assert [(a["attempt_number"], a["outcome"]) for a in attempts] == [
        (1, "retry_scheduled"),
        (2, "succeeded"),
    ]
    assert attempts[0]["error_code"] == "model_busy" and attempts[1]["error_code"] is None
    assert all(a["finished_at"] and a["latency_ms"] is not None for a in attempts)
    assert response.json()["pagination"]["total_items"] == 2


def test_attempts_are_paginated(uploader):
    run = two_attempt_run()
    page = get(uploader, f"/analysis-runs/{run.pk}/attempts?page_size=1&page=2").json()
    assert [a["attempt_number"] for a in page["data"]] == [2]
    assert page["pagination"]["total_pages"] == 2


def test_regular_users_never_see_request_ids_or_raw_replies(uploader, other):
    run = two_attempt_run()
    for client in (uploader, other):
        for attempt in data(get(client, f"/analysis-runs/{run.pk}/attempts")):
            assert "model_request_id" not in attempt and "raw_responses" not in attempt
    assert not AuditEvent.objects.filter(action="analysis.raw_replies_read").exists()


def test_admins_see_the_request_ids_and_the_raw_replies(admin):
    run = two_attempt_run()
    first, second = data(get(admin, f"/analysis-runs/{run.pk}/attempts"))
    ids = first["model_request_id"].split(", ")
    assert "req-503" in ids and f"req-{SECOND}" in ids  # the error answer too
    assert FIRST not in first["raw_responses"]  # no reply came back for the failed call
    assert first["raw_responses"][SECOND].startswith("{")
    # The second try repeated only the failed call: the others were kept.
    assert second["model_request_id"] == f"req-{FIRST}"
    assert set(second["raw_responses"]) == {FIRST}


def test_the_request_ids_of_every_call_of_a_try_are_listed(admin):
    run = succeeded_run()
    (attempt,) = data(get(admin, f"/analysis-runs/{run.pk}/attempts"))
    assert set(attempt["model_request_id"].split(", ")) == {
        f"req-{KINDS}",
        *(f"req-rules:{i}" for i in RULE_IDS),
        f"req-{SUMMARY_KEY}",
    }


def test_a_run_saved_without_a_summary_reads_with_a_null_summary(uploader):
    run = succeeded_run()
    stored = {k: v for k, v in run.result.items() if k != "photo_summary"}
    AnalysisRun.objects.filter(pk=run.pk).update(result=stored)
    result = data(get(uploader, f"/analysis-runs/{run.pk}"))["result"]
    assert result["photo_summary"] is None
    assert [a["id"] for a in result["answers"]] == RULE_IDS


def test_older_attempts_show_their_card_and_summary_replies(admin):
    run = succeeded_run()
    run.attempts.update(raw_replies=None, raw_card_reply="{card}", raw_summary_reply="{summary}")
    (attempt,) = data(get(admin, f"/analysis-runs/{run.pk}/attempts"))
    assert attempt["raw_responses"] == {"card": "{card}", "summary": "{summary}"}


def test_an_admin_reading_raw_replies_is_audited_once_per_read(admin):
    run = two_attempt_run()
    get(admin, f"/analysis-runs/{run.pk}/attempts")
    event = AuditEvent.objects.get(action="analysis.raw_replies_read")
    assert event.actor.email == "boss@example.com"
    assert (event.target_type, event.target_id) == ("analysis_run", str(run.pk))
    assert event.after == {"attempts": [1, 2]}
    get(admin, f"/analysis-runs/{run.pk}/attempts")
    assert AuditEvent.objects.filter(action="analysis.raw_replies_read").count() == 2


def test_an_admin_read_with_no_raw_reply_to_show_is_not_audited(admin):
    run = failed_run(ModelUnavailable("http", 400))  # the other calls did get answers
    AnalysisRun.objects.get(pk=run.pk).attempts.update(raw_replies=None)
    get(admin, f"/analysis-runs/{run.pk}/attempts")
    assert not AuditEvent.objects.filter(action="analysis.raw_replies_read").exists()


def test_a_running_try_has_no_end_yet(uploader):
    run = make_run()
    assert pipeline.claim_run(run.pk) is not None
    (attempt,) = data(get(uploader, f"/analysis-runs/{run.pk}/attempts"))
    assert attempt["outcome"] == "running"
    assert attempt["finished_at"] is None and attempt["latency_ms"] is None
    assert attempt["error_code"] is None


# ---------- retry ----------


def test_retry_puts_the_failed_run_back_on_the_queue_and_returns_its_status(
    uploader, django_capture_on_commit_callbacks
):
    run = failed_run(ModelUnavailable("http", 400))
    with django_capture_on_commit_callbacks(execute=False):
        response = uploader.post(f"{API}/analysis-runs/{run.pk}/retry")
    assert response.status_code == 202
    status = response.json()["data"]
    assert status["id"] == str(run.pk) and status["status"] == "queued"
    assert status["try_count"] == 0 and status["max_tries"] == 3
    assert status["error_code"] is None and status["can_retry"] is None
    assert status["started_at"] is None and status["finished_at"] is None
    assert data(get(uploader, f"/analysis-runs/{run.pk}/status"))["status"] == "queued"


def test_retry_accepts_a_failure_whose_can_retry_is_false(uploader):
    run = failed_run(reply('{"bright_natural', finish_reason="length"))
    assert data(get(uploader, f"/analysis-runs/{run.pk}"))["can_retry"] is False
    assert uploader.post(f"{API}/analysis-runs/{run.pk}/retry").status_code == 202


def test_a_retried_run_keeps_its_old_attempts_and_adds_a_new_one(uploader):
    run = failed_run(ModelUnavailable("http", 400))
    uploader.post(f"{API}/analysis-runs/{run.pk}/retry")
    assert pipeline.process(run.pk, FakeModel()) == "succeeded"
    attempts = data(get(uploader, f"/analysis-runs/{run.pk}/attempts"))
    assert [(a["attempt_number"], a["outcome"]) for a in attempts] == [
        (1, "failed"),
        (2, "succeeded"),
    ]
    detail = data(get(uploader, f"/analysis-runs/{run.pk}"))
    assert detail["try_count"] == 1  # a manual retry starts a new round


def test_only_the_uploader_or_an_admin_may_retry(uploader, other, admin):
    run = failed_run(ModelUnavailable("http", 400))
    response = other.post(f"{API}/analysis-runs/{run.pk}/retry")
    assert response.status_code == 403 and response.json()["error"]["code"] == "FORBIDDEN"
    assert AnalysisRun.objects.get(pk=run.pk).status == AnalysisRun.Status.FAILED
    assert not AuditEvent.objects.filter(action="analysis.retry").exists()
    assert admin.post(f"{API}/analysis-runs/{run.pk}/retry").status_code == 202


def test_a_second_press_and_a_run_that_is_not_failed_get_409(uploader):
    run = failed_run(ModelUnavailable("http", 400))
    assert uploader.post(f"{API}/analysis-runs/{run.pk}/retry").status_code == 202
    again = uploader.post(f"{API}/analysis-runs/{run.pk}/retry")
    assert again.status_code == 409 and again.json()["error"]["code"] == "RUN_NOT_FAILED"
    done = succeeded_run()
    response = uploader.post(f"{API}/analysis-runs/{done.pk}/retry")
    assert response.status_code == 409 and response.json()["error"]["code"] == "RUN_NOT_FAILED"


def test_retry_of_an_unknown_run_is_404_and_needs_a_session(uploader):
    assert uploader.post(f"{API}/analysis-runs/{uuid.uuid4()}/retry").status_code == 404
    run = failed_run(ModelUnavailable("http", 400))
    assert Client().post(f"{API}/analysis-runs/{run.pk}/retry").status_code in (401, 403)


# ---------- the context on an upload ----------


@pytest.fixture
def active_guideline(uploader):
    from tests.test_uploads import GUIDELINE

    return make_run(markdown=GUIDELINE).guideline_version


def post_photo(client, **fields):
    file = SimpleUploadedFile("photo.png", png_bytes(), "image/png")
    return client.post(f"{API}/submissions", {"file": file, **fields})


def test_the_upload_context_is_stored_with_the_run_and_read_back(uploader, active_guideline):
    response = post_photo(uploader, context="Is the light right for a spring campaign?")
    assert response.status_code == 202
    run_id = response.json()["data"]["run_id"]
    assert AnalysisRun.objects.get(pk=run_id).context == "Is the light right for a spring campaign?"
    assert data(get(uploader, f"/analysis-runs/{run_id}"))["context"] == (
        "Is the light right for a spring campaign?"
    )


def test_an_upload_without_context_has_a_null_context(uploader, active_guideline):
    for fields in ({}, {"context": ""}):
        run_id = post_photo(uploader, **fields).json()["data"]["run_id"]
        assert data(get(uploader, f"/analysis-runs/{run_id}"))["context"] is None


def test_a_context_of_exactly_2000_characters_is_kept_and_longer_is_refused(
    uploader, active_guideline
):
    run_id = post_photo(uploader, context="x" * 2000).json()["data"]["run_id"]
    assert len(AnalysisRun.objects.get(pk=run_id).context) == 2000
    count = Submission.objects.count()
    response = post_photo(uploader, context="x" * 2001)
    assert response.status_code == 400
    assert response.json()["error"]["field_errors"][0]["field"] == "context"
    assert Submission.objects.count() == count


def test_an_upload_is_refused_when_the_active_guideline_has_no_card(uploader):
    old = make_run(card=False, markdown="# Saved before cards existed").guideline_version
    ActiveGuideline.objects.filter(pk=1).update(guideline_version=old)
    count = Submission.objects.count()
    response = post_photo(uploader)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "NO_ANSWER_CARD"
    assert Submission.objects.count() == count


# ---------- the thumbnail ----------


def test_a_stored_photo_has_a_small_jpeg_thumbnail(other, active_guideline, uploader):
    big = io.BytesIO()
    Image.new("RGB", (1200, 800), "teal").save(big, format="PNG")
    file = SimpleUploadedFile("big.png", big.getvalue(), "image/png")
    submission_id = uploader.post(f"{API}/submissions", {"file": file}).json()["data"][
        "submission_id"
    ]
    for client in (uploader, other):  # every signed-in user may look
        response = client.get(f"{API}/submissions/{submission_id}/thumbnail")
        assert response.status_code == 200 and response["Content-Type"] == "image/jpeg"
        assert "attachment" not in response.get("Content-Disposition", "")
        image = Image.open(io.BytesIO(b"".join(response.streaming_content)))
        assert image.format == "JPEG" and image.size == (320, 213)
        assert not image.getexif()


def test_the_thumbnail_needs_a_session_and_an_existing_submission(uploader, active_guideline):
    submission_id = post_photo(uploader).json()["data"]["submission_id"]
    assert Client().get(f"{API}/submissions/{submission_id}/thumbnail").status_code == 401
    assert get(uploader, f"/submissions/{uuid.uuid4()}/thumbnail").status_code == 404


def test_a_photo_stored_before_thumbnails_existed_gets_one_when_first_asked(uploader):
    run = make_run()
    blob = run.submission.image_blob
    assert blob.derived_keys == {}
    response = get(uploader, f"/submissions/{run.submission_id}/thumbnail")
    assert response.status_code == 200
    blob.refresh_from_db()
    assert any(name.startswith("thumbnail:") for name in blob.derived_keys)


def test_a_thumbnail_is_404_when_the_original_is_gone(uploader):
    run = make_run(store_image=False)
    response = get(uploader, f"/submissions/{run.submission_id}/thumbnail")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
    assert not [key for key in MemoryStorage.objects if key.startswith("derived/")]
