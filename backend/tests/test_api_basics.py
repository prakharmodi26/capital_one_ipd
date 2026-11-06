"""Sign-in and CSRF, protection of the read endpoints, upload checks and the OpenAPI contract."""

import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client

from modules.analysis.contract import FAILURES

pytestmark = pytest.mark.django_db
API = "/api/v1"


@pytest.fixture(autouse=True)
def demo_accounts(db):
    """Signed-in users with each role."""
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


SOME_ID = "00000000-0000-4000-8000-0000000000a1"


@pytest.mark.parametrize(
    "path",
    [
        "/users",
        "/guidelines/active",
        "/guidelines/versions",
        "/submissions",
        f"/submissions/{SOME_ID}",
        f"/submissions/{SOME_ID}/runs",
        f"/submissions/{SOME_ID}/download",
        f"/submissions/{SOME_ID}/thumbnail",
        f"/analysis-runs/{SOME_ID}",
        f"/analysis-runs/{SOME_ID}/status",
        f"/analysis-runs/{SOME_ID}/attempts",
        "/history",
        "/batches",
        f"/batches/{SOME_ID}",
        f"/batches/{SOME_ID}/photos",
    ],
)
def test_every_read_endpoint_requires_a_session(path):
    assert Client().get(f"{API}{path}").status_code == 401


# --- users --------------------------------------------------------------

# Users: the admin user APIs are real now, see tests/test_admin_users.py.

# Guidelines use the database now; see tests/test_guidelines.py.


# --- submissions --------------------------------------------------------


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


# --- analysis runs -------------------------------------------------------


# --- attempts -------------------------------------------------------------


# --- retry ------------------------------------------------------------------


# --- history --------------------------------------------------------------


def test_review_queue_is_gone(user):
    assert user.get(f"{API}/review-queue").status_code == 404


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
