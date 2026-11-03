"""GET/PATCH /me: read your own profile, change it, read it again."""

import json

import pytest
from django.test import Client

from modules.accounts.models import User

pytestmark = pytest.mark.django_db
URL = "/api/v1/me"


def _sign_in(email="me@example.com", **extra):
    User.objects.create_user(email, email.split("@")[0], "a-long-test-password", **extra)
    client = Client()
    response = client.post(
        "/api/v1/auth/login",
        {"email": email, "password": "a-long-test-password"},
        content_type="application/json",
    )
    assert response.status_code == 200
    return client


def _patch(client, body):
    return client.patch(URL, json.dumps(body), content_type="application/json")


def test_me_requires_sign_in():
    assert Client().get(URL).status_code == 401
    assert _patch(Client(), {"name": "X"}).status_code == 401


def test_read_change_name_read_again():
    client = _sign_in()

    before = client.get(URL).json()["data"]
    assert before["email"] == "me@example.com"
    assert before["name"] == ""

    changed = _patch(client, {"name": "Alejandro Castillo"})
    assert changed.status_code == 200
    assert changed.json()["data"]["name"] == "Alejandro Castillo"

    after = client.get(URL).json()["data"]
    assert after["name"] == "Alejandro Castillo"
    assert User.objects.get(email="me@example.com").name == "Alejandro Castillo"


def test_patch_changes_only_the_fields_sent():
    client = _sign_in()
    _patch(client, {"name": "Ada", "team": "Brand", "preferences": {"theme": "dark"}})

    _patch(client, {"team": "Design"})

    me = client.get(URL).json()["data"]
    assert (me["name"], me["team"], me["preferences"]) == ("Ada", "Design", {"theme": "dark"})


def test_cannot_change_role_status_or_email():
    client = _sign_in()

    response = _patch(client, {"role": "admin", "status": "deactivated", "email": "x@example.com"})

    assert response.status_code == 200
    user = User.objects.get(email="me@example.com")
    assert user.role == User.Role.USER
    assert user.status == User.Status.ACTIVE


def test_only_edits_your_own_record():
    client = _sign_in()
    other = User.objects.create_user("other@example.com", "other", "a-long-test-password")

    _patch(client, {"name": "Mine"})

    other.refresh_from_db()
    assert other.name == ""


@pytest.mark.parametrize(
    "body",
    [
        {"name": "x" * 151},
        {"team": "x" * 101},
        {"preferences": "dark"},
        {"preferences": {"blob": "x" * 6000}},
    ],
)
def test_invalid_profile_is_rejected_with_field_errors(body):
    client = _sign_in()

    response = _patch(client, body)

    assert response.status_code == 400
    assert response.json()["error"]["field_errors"][0]["field"] in body


def test_new_account_starts_with_an_empty_profile():
    client = _sign_in()

    me = client.get(URL).json()["data"]

    assert (me["name"], me["team"], me["preferences"]) == ("", "", {})


def test_preferences_are_replaced_not_merged():
    client = _sign_in()
    _patch(client, {"preferences": {"theme": "dark", "density": "compact"}})

    _patch(client, {"preferences": {"theme": "light"}})

    assert client.get(URL).json()["data"]["preferences"] == {"theme": "light"}


def test_name_and_team_can_be_cleared():
    client = _sign_in()
    _patch(client, {"name": "Ada", "team": "Brand"})

    response = _patch(client, {"name": "", "team": ""})

    assert response.status_code == 200
    me = client.get(URL).json()["data"]
    assert (me["name"], me["team"]) == ("", "")


def test_profile_change_needs_a_csrf_token():
    User.objects.create_user("me@example.com", "me", "a-long-test-password")
    client = Client(enforce_csrf_checks=True)
    token = client.get("/api/v1/auth/session").cookies["csrftoken"].value
    client.post(
        "/api/v1/auth/login",
        {"email": "me@example.com", "password": "a-long-test-password"},
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )

    without = client.patch(URL, json.dumps({"name": "X"}), content_type="application/json")
    token = client.cookies["csrftoken"].value  # login hands out a new token
    with_token = client.patch(
        URL, json.dumps({"name": "X"}), content_type="application/json", HTTP_X_CSRFTOKEN=token
    )

    assert without.status_code == 403
    assert with_token.status_code == 200
    assert User.objects.get(email="me@example.com").name == "X"
