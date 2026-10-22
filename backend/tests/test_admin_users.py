"""Admin user management against the real User table (task 3.6).

Both the signed-in actors and the users they manage are real database rows.
"""

import pytest
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.sessions.models import Session
from django.test import Client

from modules.accounts.models import User

pytestmark = pytest.mark.django_db
API = "/api/v1"
GOOD_PASSWORD = "correct-horse-battery"
MISSING_ID = "00000000-0000-4000-8000-ffffffffffff"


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
def user():
    return _login("user@example.com")


@pytest.fixture
def admin():
    return _login("admin@example.com")


def _make(email="sam@example.com", username="sam", role="user"):
    return User.objects.create_user(email, username, GOOD_PASSWORD, role=role)


def _create(client, **overrides):
    body = {"email": "new@example.com", "username": "newbie", "password": GOOD_PASSWORD}
    return client.post(f"{API}/users", {**body, **overrides}, content_type="application/json")


def _patch(client, user_id, body):
    return client.patch(f"{API}/users/{user_id}", body, content_type="application/json")


def _reset(client, user_id, password):
    return client.post(
        f"{API}/users/{user_id}/password-reset",
        {"password": password},
        content_type="application/json",
    )


def _field_errors(response):
    return {e["field"] for e in response.json()["error"]["field_errors"]}


def _store_session(data):
    store = SessionStore()
    store.update(data)
    store.create()


def _session_user_ids():
    return [s.get_decoded().get("_auth_user_id") for s in Session.objects.all()]


# --- list -----------------------------------------------------------------


def test_list_shows_real_users_paginated(user):
    _make("a@example.com", "a")
    _make("b@example.com", "b")

    body = user.get(f"{API}/users").json()

    assert [u["username"] for u in body["data"]] == ["user", "a", "b"]
    assert body["pagination"]["total_items"] == 3
    assert "password" not in body["data"][0]


def test_list_requires_sign_in():
    assert Client().get(f"{API}/users").status_code == 401


# --- create ---------------------------------------------------------------


def test_admin_creates_a_real_user_with_a_hashed_password(admin):
    response = _create(admin, email="New@Example.com", role="admin")

    assert response.status_code == 201
    assert response.json()["data"]["email"] == "new@example.com"
    stored = User.objects.get(username="newbie")
    assert stored.role == "admin" and stored.is_active
    assert stored.password != GOOD_PASSWORD and stored.check_password(GOOD_PASSWORD)


def test_regular_user_cannot_create_users(user):
    assert _create(user).status_code == 403
    assert not User.objects.filter(email="new@example.com").exists()


def test_create_rejects_missing_fields(admin):
    response = admin.post(f"{API}/users", {"email": "bad"}, content_type="application/json")

    assert response.status_code == 400
    assert {"email", "username", "password"} <= _field_errors(response)


def test_create_rejects_duplicate_email_ignoring_case(admin):
    _make("sam@example.com", "sam")

    response = _create(admin, email="SAM@example.com")

    assert response.status_code == 400
    assert _field_errors(response) == {"email"}


def test_create_rejects_duplicate_username(admin):
    _make("sam@example.com", "sam")

    response = _create(admin, username="sam")

    assert response.status_code == 400
    assert _field_errors(response) == {"username"}


def test_create_rejects_weak_passwords(admin):
    assert _field_errors(_create(admin, password="1234567890")) == {"password"}  # all digits
    assert _field_errors(_create(admin, password="password123")) == {"password"}  # common


# --- role and status ------------------------------------------------------


def test_admin_changes_role(admin):
    sam = _make()

    response = _patch(admin, sam.id, {"role": "admin"})

    assert response.status_code == 200
    assert response.json()["data"]["role"] == "admin"
    sam.refresh_from_db()
    assert sam.role == "admin"


def test_deactivate_then_reactivate(admin):
    sam = _make()

    off = _patch(admin, sam.id, {"status": "deactivated"}).json()["data"]
    assert off["status"] == "deactivated" and off["deactivated_at"] is not None

    on = _patch(admin, sam.id, {"status": "active"}).json()["data"]
    assert on["status"] == "active" and on["deactivated_at"] is None


def test_deactivating_ends_only_that_users_sessions(admin):
    sam = _make()
    other = _make("other@example.com", "other")
    _store_session({"_auth_user_id": str(sam.pk)})
    _store_session({"_auth_user_id": str(other.pk)})

    _patch(admin, sam.id, {"status": "deactivated"})

    assert str(sam.pk) not in _session_user_ids()
    assert str(other.pk) in _session_user_ids()


def test_last_active_admin_cannot_be_removed(admin):
    boss = User.objects.get(email="admin@example.com")

    for change in ({"role": "user"}, {"status": "deactivated"}):
        response = _patch(admin, boss.id, change)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "LAST_ADMIN"

    _make("second@example.com", "second", role="admin")
    assert _patch(admin, boss.id, {"role": "user"}).status_code == 200


def test_regular_user_cannot_change_users(user):
    sam = _make()

    assert _patch(user, sam.id, {"role": "admin"}).status_code == 403
    sam.refresh_from_db()
    assert sam.role == "user"


def test_patch_unknown_user_is_404(admin):
    assert _patch(admin, MISSING_ID, {"role": "user"}).status_code == 404


def test_patch_rejects_invalid_values(admin):
    sam = _make()
    assert _patch(admin, sam.id, {"role": "owner"}).status_code == 400


# --- password reset -------------------------------------------------------


def test_admin_resets_password_and_ends_sessions(admin):
    sam = _make()
    _store_session({"_auth_user_id": str(sam.pk)})

    response = _reset(admin, sam.id, "brand-new-password-42")

    assert response.status_code == 204
    sam.refresh_from_db()
    assert sam.check_password("brand-new-password-42")
    assert not sam.check_password(GOOD_PASSWORD)
    assert str(sam.pk) not in _session_user_ids()


def test_password_reset_rejects_weak_password(admin):
    sam = _make()

    assert _reset(admin, sam.id, "short").status_code == 400
    sam.refresh_from_db()
    assert sam.check_password(GOOD_PASSWORD)


def test_regular_user_cannot_reset_passwords(user):
    sam = _make()
    assert _reset(user, sam.id, "brand-new-password-42").status_code == 403


def test_reset_for_unknown_user_is_404(admin):
    assert _reset(admin, MISSING_ID, "brand-new-password-42").status_code == 404


@pytest.mark.parametrize("action", ["deactivate", "reset_password"])
def test_account_changes_end_real_login_sessions(admin, action):
    sam = _make()
    clients = [Client(enforce_csrf_checks=True), Client(enforce_csrf_checks=True)]
    for client in clients:
        token = client.get(f"{API}/auth/session").cookies["csrftoken"].value
        response = client.post(
            f"{API}/auth/login",
            {"email": sam.email, "password": GOOD_PASSWORD},
            content_type="application/json",
            HTTP_X_CSRFTOKEN=token,
        )
        assert response.status_code == 200
        assert client.get(f"{API}/auth/session").status_code == 200

    if action == "deactivate":
        assert _patch(admin, sam.pk, {"status": "deactivated"}).status_code == 200
    else:
        assert _reset(admin, sam.pk, "brand-new-password-42").status_code == 204

    for client in clients:
        assert client.get(f"{API}/auth/session").status_code == 401
        token = client.cookies["csrftoken"].value
        assert (
            client.post(
                f"{API}/auth/login",
                {"email": sam.email, "password": GOOD_PASSWORD},
                content_type="application/json",
                HTTP_X_CSRFTOKEN=token,
            ).status_code
            == 401
        )
