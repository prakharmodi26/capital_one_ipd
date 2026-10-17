"""Contract tests for the Sprint 1 stub endpoints (fixed fake data, no DB rows)."""

import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client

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
        f"/guidelines/versions/{stubs.GUIDELINE_ID}",
        "/submissions",
        f"/submissions/{stubs.SUBMISSION_ALIGNED_ID}",
        f"/submissions/{stubs.SUBMISSION_ALIGNED_ID}/runs",
        f"/submissions/{stubs.SUBMISSION_ALIGNED_ID}/download",
        f"/analysis-runs/{stubs.RUN_ALIGNED_ID}",
        f"/analysis-runs/{stubs.RUN_ALIGNED_ID}/status",
        "/review-queue",
        "/history",
    ],
)
def test_every_read_endpoint_requires_a_session(path):
    assert Client().get(f"{API}{path}").status_code == 401


# --- users --------------------------------------------------------------


def test_users_list_is_paginated(user):
    body = user.get(f"{API}/users").json()
    assert {u["role"] for u in body["data"]} == {"user", "admin"}
    assert body["pagination"]["total_items"] == len(body["data"])


def test_regular_user_cannot_create_users(user):
    response = user.post(
        f"{API}/users",
        {"email": "n@example.com", "username": "n", "password": "pw-12345-xyz", "role": "user"},
        content_type="application/json",
    )
    assert response.status_code == 403


def test_admin_can_create_user(admin):
    response = admin.post(
        f"{API}/users",
        {"email": "n@example.com", "username": "n", "password": "pw-12345-xyz", "role": "user"},
        content_type="application/json",
    )
    assert response.status_code == 201
    assert response.json()["data"]["email"] == "n@example.com"


def test_create_user_validates_input(admin):
    response = admin.post(f"{API}/users", {"email": "bad"}, content_type="application/json")
    assert response.status_code == 400
    fields = {e["field"] for e in response.json()["error"]["field_errors"]}
    assert {"email", "username", "password"} <= fields


def test_admin_can_patch_and_reset_password(admin):
    uid = stubs.USER_ID
    patched = admin.patch(
        f"{API}/users/{uid}", {"status": "deactivated"}, content_type="application/json"
    )
    assert patched.status_code == 200 and patched.json()["data"]["status"] == "deactivated"
    assert admin.post(f"{API}/users/{uid}/password-reset").status_code == 204


def test_regular_user_cannot_patch_user(user):
    response = user.patch(
        f"{API}/users/{stubs.USER_ID}", {"role": "admin"}, content_type="application/json"
    )
    assert response.status_code == 403


# --- guidelines ---------------------------------------------------------


def test_active_guideline(user):
    data = user.get(f"{API}/guidelines/active").json()["data"]
    assert data["is_active"] is True and data["markdown"]


def test_guideline_versions_list_and_detail(user):
    assert user.get(f"{API}/guidelines/versions").json()["pagination"]["total_items"] >= 1
    assert user.get(f"{API}/guidelines/versions/{stubs.GUIDELINE_ID}").status_code == 200
    assert user.get(f"{API}/guidelines/versions/{stubs.MISSING_ID}").status_code == 404


def test_save_and_activate_are_admin_only(user, admin):
    body = {"markdown": "# New", "expected_sequence": 1}
    assert (
        user.post(f"{API}/guidelines/versions", body, content_type="application/json").status_code
        == 403
    )
    created = admin.post(f"{API}/guidelines/versions", body, content_type="application/json")
    assert created.status_code == 201 and created.json()["data"]["is_active"] is True
    path = f"{API}/guidelines/versions/{stubs.GUIDELINE_ID}/activate"
    assert user.post(path).status_code == 403
    assert admin.post(path).status_code == 200


def test_stale_guideline_save_is_409(admin):
    response = admin.post(
        f"{API}/guidelines/versions",
        {"markdown": "# New", "expected_sequence": 99},
        content_type="application/json",
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "GUIDELINE_CONFLICT"


# --- submissions and runs ----------------------------------------------


def png():
    return SimpleUploadedFile("p.png", b"\x89PNG\r\n\x1a\n" + b"0" * 32, content_type="image/png")


def test_submission_list_shows_mixed_states(user):
    body = user.get(f"{API}/submissions").json()
    statuses = {s["status"] for s in body["data"]}
    assert {"succeeded", "failed", "processing"} <= statuses
    assert body["pagination"]["total_items"] == len(body["data"])


def test_submission_detail_and_runs(user):
    detail = user.get(f"{API}/submissions/{stubs.SUBMISSION_ALIGNED_ID}").json()["data"]
    assert detail["effective_verdict"] == "aligned"
    runs = user.get(f"{API}/submissions/{stubs.SUBMISSION_ALIGNED_ID}/runs").json()
    assert runs["data"][0]["id"] == str(stubs.RUN_ALIGNED_ID)
    assert user.get(f"{API}/submissions/{stubs.MISSING_ID}").status_code == 404


def test_upload_returns_202_with_independent_ids(user):
    response = user.post(f"{API}/submissions", {"file": png()})
    data = response.json()["data"]
    assert response.status_code == 202
    assert data["submission_id"] != data["run_id"] and data["status"] == "queued"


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


def test_download_streams_image_bytes(user):
    response = user.get(f"{API}/submissions/{stubs.SUBMISSION_ALIGNED_ID}/download")
    assert response.status_code == 200
    assert response["Content-Type"] == "image/png"
    assert b"".join(response.streaming_content).startswith(b"\x89PNG")


def test_run_detail_has_provenance_and_four_characteristics(user):
    run = user.get(f"{API}/analysis-runs/{stubs.RUN_ALIGNED_ID}").json()["data"]
    names = {c["name"] for c in run["result"]["characteristics"]}
    assert names == {"lighting", "color_balance", "focal_point", "framing"}
    assert run["guideline_version_id"] == str(stubs.GUIDELINE_ID)
    assert run["computed_verdict"] == "aligned"


def test_failed_run_has_no_verdict_or_result(user):
    run = user.get(f"{API}/analysis-runs/{stubs.RUN_FAILED_ID}").json()["data"]
    assert run["status"] == "failed" and run["result"] is None and run["computed_verdict"] is None


def test_run_status_is_light(user):
    data = user.get(f"{API}/analysis-runs/{stubs.RUN_PROCESSING_ID}/status").json()["data"]
    assert data == {
        "id": str(stubs.RUN_PROCESSING_ID),
        "status": "processing",
        "started_at": data["started_at"],
        "finished_at": None,
        "error_category": None,
    }


def test_unknown_run_is_404(user):
    assert user.get(f"{API}/analysis-runs/{stubs.MISSING_ID}").status_code == 404


# --- review queue and history ------------------------------------------


def test_review_queue_only_contains_needs_review(user):
    body = user.get(f"{API}/review-queue").json()
    assert body["data"] and all(s["effective_verdict"] == "needs_review" for s in body["data"])


def test_history_lists_all_and_filters_by_status(user):
    everything = user.get(f"{API}/history").json()
    failed = user.get(f"{API}/history?status=failed").json()
    assert len(failed["data"]) < len(everything["data"])
    assert all(s["status"] == "failed" for s in failed["data"])
    assert user.get(f"{API}/history?status=bogus").status_code == 400


# --- OpenAPI contract ---------------------------------------------------


def test_schema_documents_the_data_envelope():
    schema = Client().get("/api/schema?format=json").json()
    session = schema["paths"]["/api/v1/auth/session"]["get"]["responses"]["200"]
    body = session["content"]["application/json"]["schema"]
    assert body["required"] == ["data"] and "data" in body["properties"]
    assert "/api/v1/submissions" in schema["paths"]
