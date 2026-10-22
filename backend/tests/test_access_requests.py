"""Access requests: people ask for an account and an admin approves or rejects."""

import pytest
from django.test import Client

from modules.accounts.models import AccessRequest, User

pytestmark = pytest.mark.django_db
API = "/api/v1"
GOOD_PASSWORD = "correct-horse-battery"


def _login(email):
    User.objects.create_user(
        email,
        email.split("@")[0],
        "password",
        role=User.Role.ADMIN if email == "admin@example.com" else User.Role.USER,
    )
    client = Client()
    response = client.post(
        f"{API}/auth/login",
        {"email": email, "password": "password"},
        content_type="application/json",
    )
    assert response.status_code == 200
    return client


@pytest.fixture
def anon():
    return Client()


@pytest.fixture
def user():
    return _login("user@example.com")


@pytest.fixture
def admin():
    return _login("admin@example.com")


def _submit(client, **overrides):
    body = {
        "email": "new@example.com",
        "username": "newbie",
        "password": GOOD_PASSWORD,
        "reason": "joining the brand team",
    }
    return client.post(
        f"{API}/access-requests", {**body, **overrides}, content_type="application/json"
    )


def _decide(client, request_id, action):
    return client.post(f"{API}/access-requests/{request_id}/{action}")


def _error_code(response):
    return response.json()["error"]["code"]


# --- sending a request ----------------------------------------------------


def test_anyone_can_send_a_request_and_the_password_is_hashed(anon):
    response = _submit(anon, email="New@Example.com")

    assert response.status_code == 201
    body = response.json()["data"]
    assert body["email"] == "new@example.com"
    assert body["status"] == "pending"
    assert "password" not in body and "password_hash" not in body

    saved = AccessRequest.objects.get()
    assert saved.password_hash.startswith("argon2")
    assert GOOD_PASSWORD not in saved.password_hash


def test_only_one_pending_request_per_email(anon):
    _submit(anon)
    response = _submit(anon, username="someone-else")
    assert response.status_code == 400
    assert AccessRequest.objects.count() == 1


def test_cannot_request_an_email_or_username_that_already_has_an_account(anon):
    User.objects.create_user("taken@example.com", "taken", GOOD_PASSWORD)
    assert _submit(anon, email="taken@example.com").status_code == 400
    assert _submit(anon, username="taken").status_code == 400


def test_weak_password_is_refused(anon):
    assert _submit(anon, password="1234567890").status_code == 400


# --- the admin list -------------------------------------------------------


def test_only_admins_can_see_requests(anon, user, admin):
    _submit(anon)
    assert anon.get(f"{API}/access-requests").status_code == 401
    assert user.get(f"{API}/access-requests").status_code == 403

    response = admin.get(f"{API}/access-requests")
    assert response.status_code == 200
    assert [r["email"] for r in response.json()["data"]] == ["new@example.com"]


# --- approve and reject ---------------------------------------------------


def test_approving_creates_an_account_with_the_chosen_password(anon, admin):
    request_id = _submit(anon).json()["data"]["id"]

    response = _decide(admin, request_id, "approve")

    assert response.status_code == 201
    created = User.objects.get(email="new@example.com")
    assert created.username == "newbie"
    assert created.role == User.Role.USER
    assert created.check_password(GOOD_PASSWORD)

    closed = AccessRequest.objects.get(pk=request_id)
    assert closed.status == AccessRequest.Status.APPROVED
    assert closed.decided_at is not None
    assert closed.decided_by == User.objects.get(email="admin@example.com")
    assert closed.password_hash == ""
    assert admin.get(f"{API}/access-requests").json()["data"] == []


def test_a_request_can_only_be_decided_once(anon, admin):
    request_id = _submit(anon).json()["data"]["id"]
    _decide(admin, request_id, "approve")

    for action in ("approve", "reject"):
        response = _decide(admin, request_id, action)
        assert response.status_code == 409
        assert _error_code(response) == "REQUEST_DECIDED"
    assert User.objects.filter(email="new@example.com").count() == 1


def test_approve_fails_if_the_account_was_made_in_the_meantime(anon, admin):
    request_id = _submit(anon).json()["data"]["id"]
    User.objects.create_user("new@example.com", "made-by-hand", GOOD_PASSWORD)

    response = _decide(admin, request_id, "approve")

    assert response.status_code == 409
    assert _error_code(response) == "ACCOUNT_EXISTS"
    assert AccessRequest.objects.get(pk=request_id).status == AccessRequest.Status.PENDING


def test_rejecting_creates_no_account_and_they_can_ask_again(anon, admin):
    request_id = _submit(anon).json()["data"]["id"]

    response = _decide(admin, request_id, "reject")

    assert response.status_code == 200
    assert response.json()["data"]["status"] == "rejected"
    assert not User.objects.filter(email="new@example.com").exists()
    assert _submit(anon).status_code == 201


def test_regular_users_cannot_decide(anon, user):
    request_id = _submit(anon).json()["data"]["id"]
    assert _decide(user, request_id, "approve").status_code == 403
    assert _decide(user, request_id, "reject").status_code == 403


def test_unknown_request_is_404(admin):
    missing = "00000000-0000-0000-0000-000000000000"
    assert _decide(admin, missing, "approve").status_code == 404
