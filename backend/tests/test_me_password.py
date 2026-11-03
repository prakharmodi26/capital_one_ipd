"""POST /me/password: change your own password, then sign in with the new one."""

import json

import pytest
from django.contrib.sessions.models import Session
from django.test import Client

from modules.accounts.models import User

pytestmark = pytest.mark.django_db
URL = "/api/v1/me/password"
EMAIL = "me@example.com"
OLD = "a-long-test-password"
NEW = "a-brand-new-passphrase"


def _login(email=EMAIL, password=OLD, client=None):
    client = client or Client()
    response = client.post(
        "/api/v1/auth/login",
        {"email": email, "password": password},
        content_type="application/json",
    )
    return client, response


def _sign_in(email=EMAIL):
    User.objects.create_user(email, email.split("@")[0], OLD)
    client, response = _login(email)
    assert response.status_code == 200
    return client


def _change(client, current=OLD, new=NEW):
    body = {"current_password": current, "new_password": new}
    return client.post(URL, json.dumps(body), content_type="application/json")


def test_requires_sign_in():
    assert _change(Client()).status_code == 401


def test_change_password_then_sign_in_with_the_new_one():
    client = _sign_in()

    response = _change(client)

    assert response.status_code == 204
    assert _login(password=NEW)[1].status_code == 200
    assert _login(password=OLD)[1].status_code == 401


def test_this_session_stays_signed_in_on_a_new_session_id():
    client = _sign_in()
    old_id = client.cookies["sessionid"].value

    _change(client)

    assert client.cookies["sessionid"].value != old_id
    assert client.get("/api/v1/me").status_code == 200
    replay = Client()
    replay.cookies["sessionid"] = old_id
    assert replay.get("/api/v1/me").status_code == 401


def test_other_sessions_are_signed_out():
    client = _sign_in()
    other, _ = _login()
    assert other.get("/api/v1/me").status_code == 200

    _change(client)

    assert other.get("/api/v1/me").status_code == 401


def test_wrong_current_password_changes_nothing():
    client = _sign_in()

    response = _change(client, current="not-my-password")

    assert response.status_code == 400
    assert response.json()["error"]["field_errors"][0]["field"] == "current_password"
    assert User.objects.get(email=EMAIL).check_password(OLD)


@pytest.mark.parametrize("new", ["short", "1234567890123", "password1234", OLD])
def test_weak_or_unchanged_new_password_is_rejected(new):
    client = _sign_in()

    response = _change(client, new=new)

    assert response.status_code == 400
    assert response.json()["error"]["field_errors"][0]["field"] == "new_password"
    assert User.objects.get(email=EMAIL).check_password(OLD)


def test_only_changes_your_own_password():
    client = _sign_in()
    other = User.objects.create_user("other@example.com", "other", OLD)

    _change(client)

    other.refresh_from_db()
    assert other.check_password(OLD)


def test_missing_fields_are_rejected():
    client = _sign_in()

    response = client.post(URL, json.dumps({}), content_type="application/json")

    assert response.status_code == 400
    fields = {e["field"] for e in response.json()["error"]["field_errors"]}
    assert fields == {"current_password", "new_password"}


def test_new_password_too_close_to_the_email_is_rejected():
    client = _sign_in("alejandro.castillo@example.com")

    response = _change(client, new="alejandro.castillo")

    assert response.status_code == 400
    assert response.json()["error"]["field_errors"][0]["field"] == "new_password"


def test_spaces_in_the_new_password_are_kept():
    client = _sign_in()

    _change(client, new="  spaced passphrase  ")

    user = User.objects.get(email=EMAIL)
    assert user.check_password("  spaced passphrase  ")
    assert not user.check_password("spaced passphrase")


def test_new_password_is_stored_hashed():
    client = _sign_in()

    _change(client)

    stored = User.objects.get(email=EMAIL).password
    assert NEW not in stored
    assert stored.startswith("argon2")


def test_password_change_needs_a_csrf_token():
    User.objects.create_user(EMAIL, "me", OLD)
    client = Client(enforce_csrf_checks=True)
    token = client.get("/api/v1/auth/session").cookies["csrftoken"].value
    client.post(
        "/api/v1/auth/login",
        {"email": EMAIL, "password": OLD},
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )

    response = _change(client)

    assert response.status_code == 403
    assert User.objects.get(email=EMAIL).check_password(OLD)


def test_signed_out_session_cannot_change_the_password_back():
    client = _sign_in()
    other, _ = _login()

    _change(client)

    assert _change(other, current=NEW, new="yet-another-passphrase").status_code == 401
    assert User.objects.get(email=EMAIL).check_password(NEW)


def test_other_peoples_sessions_are_not_touched():
    client = _sign_in()
    User.objects.create_user("other@example.com", "other", OLD)
    other_person, _ = _login("other@example.com")

    _change(client)

    assert other_person.get("/api/v1/me").status_code == 200


def test_only_one_session_is_left_after_the_change():
    client = _sign_in()
    _login()
    _login()

    _change(client)

    mine = [s for s in Session.objects.all() if s.get_decoded().get("_auth_user_id")]
    assert len(mine) == 1
    assert mine[0].session_key == client.cookies["sessionid"].value
