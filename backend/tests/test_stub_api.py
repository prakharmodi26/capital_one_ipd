"""Contract tests for the stub endpoints: fixed fake data in the final shapes (no DB rows)."""

import io
from datetime import datetime, timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client

from modules.analysis.contract import FAILURES
from shared import stubs

pytestmark = pytest.mark.django_db
API = "/api/v1"


@pytest.fixture(autouse=True)
def demo_accounts(db):
    """Login is real now; the stub endpoints just need signed-in users with each role."""
    from modules.accounts.models import User

    User.objects.create_user("user@example.com", "demo-user", "password")
    User.objects.create_user("admin@example.com", "demo-admin", "password", role=User.Role.ADMIN)


def login(email="user@example.com", password="password", **client_kw):
    client = Client(**client_kw)
    response = client.post(
        f"{API}/auth/login", {"email": email, "password": password}, content_type="application/json"
    )
    return client, response


@pytest.fixture
def user():
    return login()[0]


@pytest.fixture
def admin():
    return login("admin@example.com")[0]


# --- auth ---------------------------------------------------------------


def test_session_is_401_without_login():
    response = Client().get(f"{API}/auth/session")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"


def test_login_returns_user_and_session_cookie():
    client, response = login()
    assert response.status_code == 200
    assert response.json()["data"]["user"]["role"] == "user"
    assert "sessionid" in client.cookies


def test_bad_credentials_do_not_authenticate():
    client, response = login(password="nope")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_CREDENTIALS"
    assert client.get(f"{API}/auth/session").status_code == 401


def test_session_returns_current_user_after_login(admin):
    assert admin.get(f"{API}/auth/session").json()["data"]["user"]["role"] == "admin"


def test_logout_ends_the_session(user):
    assert user.post(f"{API}/auth/logout").status_code == 204
    assert user.get(f"{API}/auth/session").status_code == 401


def test_state_changing_request_requires_csrf_when_signed_in():
    client = Client(enforce_csrf_checks=True)
    token = client.get(f"{API}/auth/session").cookies["csrftoken"].value
    client.post(
        f"{API}/auth/login",
        {"email": "user@example.com", "password": "password"},
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )
    response = client.post(f"{API}/auth/logout")  # signed in, but no token header
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_session_endpoint_sets_csrf_cookie():
    assert "csrftoken" in Client().get(f"{API}/auth/session").cookies


# --- protection ---------------------------------------------------------


@pytest.mark.parametrize(
    "path",
    [
        "/users",
        "/guidelines/active",
        "/guidelines/versions",
        "/submissions",
        f"/submissions/{stubs.SUBMISSION_SUCCEEDED_ID}",
        f"/submissions/{stubs.SUBMISSION_SUCCEEDED_ID}/runs",
        f"/submissions/{stubs.SUBMISSION_SUCCEEDED_ID}/download",
        f"/submissions/{stubs.SUBMISSION_SUCCEEDED_ID}/thumbnail",
        f"/analysis-runs/{stubs.RUN_SUCCEEDED_ID}",
        f"/analysis-runs/{stubs.RUN_SUCCEEDED_ID}/status",
        f"/analysis-runs/{stubs.RUN_SUCCEEDED_ID}/attempts",
        "/history",
        "/batches",
        f"/batches/{stubs.BATCH_PROCESSING_ID}",
        f"/batches/{stubs.BATCH_PROCESSING_ID}/photos",
    ],
)
def test_every_read_endpoint_requires_a_session(path):
    assert Client().get(f"{API}{path}").status_code == 401


# --- users --------------------------------------------------------------

# Users: the admin user APIs are real now, see tests/test_admin_users.py.

# Guidelines use the database now; see tests/test_guidelines.py.


# --- submissions --------------------------------------------------------


def test_submission_list_shows_mixed_states_newest_first(user):
    body = user.get(f"{API}/submissions").json()
    statuses = {s["status"] for s in body["data"]}
    assert {"succeeded", "failed", "processing", "queued"} <= statuses
    assert body["pagination"]["total_items"] == len(body["data"])
    created = [s["created_at"] for s in body["data"]]
    assert created == sorted(created, reverse=True)


def test_submission_has_uploader_and_no_verdict(user):
    detail = user.get(f"{API}/submissions/{stubs.SUBMISSION_CONTEXT_ID}").json()["data"]
    assert detail["uploaded_by"] == {
        "id": str(stubs.DEMO_USER_ID),
        "username": "demo_user",
    }
    assert detail["status"] == "succeeded" and detail["primary_run_id"]
    assert not {k for k in detail if "verdict" in k}
    # The context and the pinned guideline belong to the run, not the submission.
    assert not {"context", "guideline_version_id", "guideline_sequence"} & set(detail)


def test_submission_detail_and_runs(user):
    runs = user.get(f"{API}/submissions/{stubs.SUBMISSION_SUCCEEDED_ID}/runs").json()
    assert runs["data"][0]["id"] == str(stubs.RUN_SUCCEEDED_ID)
    assert user.get(f"{API}/submissions/{stubs.MISSING_ID}").status_code == 404


def test_a_failed_submission_carries_the_failure_code(user):
    detail = user.get(f"{API}/submissions/{stubs.SUBMISSION_TOO_LONG_ID}").json()["data"]
    assert detail["error_code"] == "model_output_too_long"
    assert detail["error_message"] and detail["can_retry"] is False


def test_the_photos_of_a_draft_batch_are_not_in_any_list(user):
    ids = {s["id"] for s in user.get(f"{API}/submissions").json()["data"]}
    draft_photo = next(p for p in stubs.BATCH_PHOTOS[stubs.BATCH_DRAFT_ID] if p["submission_id"])
    assert str(draft_photo["submission_id"]) not in ids
    detail = user.get(f"{API}/submissions/{draft_photo['submission_id']}").json()["data"]
    assert detail["latest_run_id"] is None and detail["status"] is None


# Successful uploads are real now (stored in object storage); see tests/test_uploads.py.


def test_upload_rejects_non_image_with_415(user):
    bad = SimpleUploadedFile("x.txt", b"hello", content_type="text/plain")
    response = user.post(f"{API}/submissions", {"file": bad})
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"


def test_upload_rejects_oversize_with_413(user):
    big = SimpleUploadedFile(
        "big.png", io.BytesIO(b"0" * (20 * 1024 * 1024 + 1)).read(), "image/png"
    )
    response = user.post(f"{API}/submissions", {"file": big})
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"


def test_upload_requires_a_file(user):
    assert user.post(f"{API}/submissions", {}).status_code == 400


def test_upload_context_over_2000_characters_is_rejected(user):
    png = SimpleUploadedFile("a.png", stubs.PNG_BYTES, content_type="image/png")
    response = user.post(f"{API}/submissions", {"file": png, "context": "x" * 2001})
    assert response.status_code == 400
    assert response.json()["error"]["field_errors"][0]["field"] == "context"


def test_download_streams_image_bytes(user):
    response = user.get(f"{API}/submissions/{stubs.SUBMISSION_SUCCEEDED_ID}/download")
    assert response.status_code == 200
    assert response["Content-Type"] == "image/png"
    assert b"".join(response.streaming_content).startswith(b"\x89PNG")


def test_thumbnail_is_a_small_jpeg(user):
    response = user.get(f"{API}/submissions/{stubs.SUBMISSION_SUCCEEDED_ID}/thumbnail")
    assert response.status_code == 200
    assert response["Content-Type"] == "image/jpeg"
    assert b"".join(response.streaming_content).startswith(b"\xff\xd8")
    assert user.get(f"{API}/submissions/{stubs.MISSING_ID}/thumbnail").status_code == 404


# --- analysis runs -------------------------------------------------------


def test_run_detail_answers_every_criterion_of_the_card(user):
    run = user.get(f"{API}/analysis-runs/{stubs.RUN_SUCCEEDED_ID}").json()["data"]
    ids = [a["id"] for a in run["result"]["answers"]]
    assert ids == [c[0] for c in stubs.CARD_CRITERIA] and len(ids) == 24
    assert run["result"]["result_version"] == "result-1"
    assert run["provenance"]["guideline_version_id"] == str(stubs.GUIDELINE_ID)
    assert run["measurements"] is None and run["provenance"]["measurement_pack_version"] is None
    assert not {k for k in run if "verdict" in k}


def test_run_answer_shape(user):
    answers = user.get(f"{API}/analysis-runs/{stubs.RUN_SUCCEEDED_ID}").json()["data"]["result"][
        "answers"
    ]
    scored = next(a for a in answers if a["score"] is not None)
    assert set(scored) == {
        "id",
        "name",
        "weight",
        "must_pass",
        "answer",
        "score",
        "confidence",
        "score_probabilities",
        "evidence",
    }
    assert set(scored["score_probabilities"]) == {
        "100",
        "75",
        "50",
        "25",
        "0",
        "cannot_assess",
        "not_applicable",
    }
    unscored = next(a for a in answers if a["answer"] == "not_applicable")
    assert unscored["score"] is None


def test_probabilities_are_null_when_the_model_gave_none(user):
    run = user.get(f"{API}/analysis-runs/{stubs.RUN_CONTEXT_ID}").json()["data"]
    assert all(a["confidence"] is None for a in run["result"]["answers"])
    assert all(a["score_probabilities"] is None for a in run["result"]["answers"])


def test_response_to_user_only_when_context_was_given(user):
    plain = user.get(f"{API}/analysis-runs/{stubs.RUN_SUCCEEDED_ID}").json()["data"]
    asked = user.get(f"{API}/analysis-runs/{stubs.RUN_CONTEXT_ID}").json()["data"]
    assert plain["context"] is None and plain["result"]["photo_summary"]["response_to_user"] is None
    assert asked["context"] and asked["result"]["photo_summary"]["response_to_user"]


def test_failed_run_has_error_fields_and_no_result(user):
    run = user.get(f"{API}/analysis-runs/{stubs.RUN_FAILED_ID}").json()["data"]
    assert run["status"] == "failed" and run["result"] is None
    assert run["error_code"] == "model_busy"
    assert run["error_message"] and run["can_retry"] is True
    assert run["try_count"] == run["max_tries"] == 3


def test_run_status_is_light_and_has_no_queue_position(user):
    data = user.get(f"{API}/analysis-runs/{stubs.RUN_PROCESSING_ID}/status").json()["data"]
    assert set(data) == {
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
    assert data["status"] == "processing" and data["finished_at"] is None


def test_a_run_waiting_to_retry_is_queued_with_a_retry_time(user):
    data = user.get(f"{API}/analysis-runs/{stubs.RUN_RETRY_WAIT_ID}/status").json()["data"]
    assert data["status"] == "queued" and data["retry_at"] and data["try_count"] == 1
    assert data["error_code"] is None
    attempts = user.get(f"{API}/analysis-runs/{stubs.RUN_RETRY_WAIT_ID}/attempts").json()["data"]
    (try_one,) = attempts
    waited = datetime.fromisoformat(data["retry_at"]) - datetime.fromisoformat(
        try_one["finished_at"]
    )
    assert waited == timedelta(seconds=10)  # the first default wait (ADR 0011)


def test_unknown_run_is_404(user):
    assert user.get(f"{API}/analysis-runs/{stubs.MISSING_ID}").status_code == 404
    assert user.get(f"{API}/analysis-runs/{stubs.MISSING_ID}/status").status_code == 404
    assert user.get(f"{API}/analysis-runs/{stubs.MISSING_ID}/attempts").status_code == 404


# --- attempts -------------------------------------------------------------


def test_attempts_list_each_try(user):
    body = user.get(f"{API}/analysis-runs/{stubs.RUN_FAILED_ID}/attempts").json()
    assert [a["attempt_number"] for a in body["data"]] == [1, 2, 3]
    assert [a["outcome"] for a in body["data"]] == ["retry_scheduled", "retry_scheduled", "failed"]
    assert {a["error_code"] for a in body["data"]} == {"model_busy"}
    assert body["pagination"]["total_items"] == 3


def test_attempts_hide_model_details_from_regular_users(user):
    attempt = user.get(f"{API}/analysis-runs/{stubs.RUN_OTHER_FAILED_ID}/attempts").json()["data"][
        0
    ]
    assert "raw_responses" not in attempt and "model_request_id" not in attempt
    assert attempt["error_code"] == "model_output_invalid" and attempt["latency_ms"]


def test_admins_see_raw_replies(admin):
    attempt = admin.get(f"{API}/analysis-runs/{stubs.RUN_OTHER_FAILED_ID}/attempts").json()["data"][
        0
    ]
    assert attempt["raw_responses"]["card"] and attempt["model_request_id"]


def test_a_running_try_has_no_end_yet(user):
    attempt = user.get(f"{API}/analysis-runs/{stubs.RUN_PROCESSING_ID}/attempts").json()["data"][0]
    assert attempt["outcome"] == "running" and attempt["finished_at"] is None


# --- retry ------------------------------------------------------------------


def test_retry_puts_a_failed_run_back_on_the_queue(user):
    response = user.post(f"{API}/analysis-runs/{stubs.RUN_FAILED_ID}/retry")
    assert response.status_code == 202
    data = response.json()["data"]
    assert data["status"] == "queued" and data["try_count"] == 0
    assert data["error_code"] is None and data["can_retry"] is None


@pytest.mark.parametrize("run_id", [stubs.RUN_SUCCEEDED_ID, stubs.RUN_RETRY_WAIT_ID])
def test_retry_of_a_run_that_is_not_failed_is_409(user, run_id):
    response = user.post(f"{API}/analysis-runs/{run_id}/retry")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "RUN_NOT_FAILED"


def test_can_retry_false_is_only_a_hint_and_the_retry_is_accepted(user):
    run = stubs.RUN_TOO_LONG_ID
    assert user.get(f"{API}/analysis-runs/{run}/status").json()["data"]["can_retry"] is False
    response = user.post(f"{API}/analysis-runs/{run}/retry")
    assert response.status_code == 202
    assert response.json()["data"]["status"] == "queued"


def test_only_the_uploader_or_an_admin_may_retry(user, admin):
    run = stubs.RUN_OTHER_FAILED_ID  # uploaded by a teammate
    assert user.post(f"{API}/analysis-runs/{run}/retry").status_code == 403
    assert admin.post(f"{API}/analysis-runs/{run}/retry").status_code == 202


def test_retry_of_an_unknown_run_is_404(user):
    assert user.post(f"{API}/analysis-runs/{stubs.MISSING_ID}/retry").status_code == 404


# --- history --------------------------------------------------------------


def test_review_queue_is_gone(user):
    assert user.get(f"{API}/review-queue").status_code == 404


def test_history_lists_started_photos_and_filters_by_status(user):
    everything = user.get(f"{API}/history").json()
    failed = user.get(f"{API}/history?status=failed").json()
    assert 0 < len(failed["data"]) < len(everything["data"])
    assert all(s["status"] == "failed" for s in failed["data"])
    assert user.get(f"{API}/history?status=bogus").status_code == 400


def names(response):
    return {s["original_filename"] for s in response.json()["data"]}


def test_history_filters_by_filename_uploader_and_source(user):
    assert names(user.get(f"{API}/history?filename=HARBOR")) == {"harbor.png"}
    mine = user.get(f"{API}/history?uploaded_by={stubs.TEAMMATE_ID}")
    assert names(mine) >= {"teammate_photo.png"}
    assert all(s["uploaded_by"]["username"] == "teammate" for s in mine.json()["data"])
    batch = user.get(f"{API}/history?source=batch").json()["data"]
    assert batch and all(s["batch_id"] for s in batch)
    live = user.get(f"{API}/history?source=live").json()["data"]
    assert live and not any(s["batch_id"] for s in live)


def test_history_filters_by_batch_guideline_and_dates(user):
    in_batch = user.get(f"{API}/history?batch_id={stubs.BATCH_COMPLETED_ID}").json()["data"]
    assert len(in_batch) == 5 and {s["batch_id"] for s in in_batch} == {
        str(stubs.BATCH_COMPLETED_ID)
    }
    other_guideline = user.get(f"{API}/history?guideline_version_id={stubs.MISSING_ID}")
    assert other_guideline.json()["data"] == []
    pinned = user.get(f"{API}/history?guideline_version_id={stubs.GUIDELINE_ID}").json()
    assert pinned["pagination"] == user.get(f"{API}/history").json()["pagination"]
    after = user.get(f"{API}/history?created_from=2026-10-04T00:00:00Z").json()["data"]
    assert after and all(s["created_at"] >= "2026-10-04" for s in after)
    before = user.get(f"{API}/history?created_to=2026-10-04T00:00:00Z").json()["data"]
    assert before and all(s["created_at"] < "2026-10-04" for s in before)
    assert user.get(f"{API}/history?created_from=yesterday").status_code == 400


def test_history_filters_combine_with_and(user):
    response = user.get(
        f"{API}/history?status=failed&source=batch&batch_id={stubs.BATCH_COMPLETED_ID}"
    )
    assert len(response.json()["data"]) == 2


def test_history_has_pages(user):
    page = user.get(f"{API}/history?page_size=3").json()
    assert len(page["data"]) == 3 and page["pagination"]["total_pages"] > 1


# --- OpenAPI contract ---------------------------------------------------


@pytest.fixture(scope="module")
def schema():
    return Client().get("/api/schema?format=json").json()


def test_schema_documents_the_data_envelope(schema):
    session = schema["paths"]["/api/v1/auth/session"]["get"]["responses"]["200"]
    body = session["content"]["application/json"]["schema"]
    assert body["required"] == ["data"] and "data" in body["properties"]
    assert "/api/v1/submissions" in schema["paths"]


def test_schema_has_every_new_route_and_no_review_queue(schema):
    paths = set(schema["paths"])
    assert {
        "/api/v1/analysis-runs/{run_id}/attempts",
        "/api/v1/analysis-runs/{run_id}/retry",
        "/api/v1/submissions/{submission_id}/thumbnail",
        "/api/v1/batches",
        "/api/v1/batches/{batch_id}",
        "/api/v1/batches/{batch_id}/photos",
        "/api/v1/batches/{batch_id}/uploads",
        "/api/v1/batches/{batch_id}/start",
        "/api/v1/batches/{batch_id}/cancel",
        "/api/v1/batches/{batch_id}/retry-failures",
    } <= paths
    assert "/api/v1/review-queue" not in paths


def query_parameters(schema, path):
    return {p["name"] for p in schema["paths"][path]["get"]["parameters"] if p["in"] == "query"}


def test_schema_documents_the_list_filters(schema):
    assert {
        "filename",
        "status",
        "uploaded_by",
        "created_from",
        "created_to",
        "batch_id",
        "guideline_version_id",
        "source",
    } <= query_parameters(schema, "/api/v1/history")
    assert {"created_by", "status"} <= query_parameters(schema, "/api/v1/batches")


def test_schema_has_no_verdict_or_characteristics_on_runs_and_submissions(schema):
    components = schema["components"]["schemas"]
    for name in ("AnalysisRun", "RunStatus", "Submission", "RunResult", "Batch", "BatchPhoto"):
        assert name in components, name
        assert not [p for p in components[name]["properties"] if "verdict" in p]
    assert "Characteristic" not in components
    assert "answers" in components["RunResult"]["properties"]


def test_schema_documents_the_failure_codes_and_error_cases(schema):
    components = schema["components"]["schemas"]
    listed = [c for c in components["RunStatus"]["properties"]["error_code"]["enum"] if c]
    assert listed == list(FAILURES) and len(listed) == 10
    retry = schema["paths"]["/api/v1/analysis-runs/{run_id}/retry"]["post"]["responses"]
    assert {"202", "403", "404", "409", "429"} <= set(retry)
    start = schema["paths"]["/api/v1/batches/{batch_id}/start"]["post"]["responses"]
    assert "NO_ANSWER_CARD" in start["409"]["description"]
    upload = schema["paths"]["/api/v1/submissions"]["post"]["responses"]
    assert "RATE_LIMITED" in upload["429"]["description"]
    assert "context" in components["SubmissionCreateRequest"]["properties"]
