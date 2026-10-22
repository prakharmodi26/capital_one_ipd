import pytest
from django.test import Client

from modules.accounts.models import User

pytestmark = pytest.mark.django_db
API = "/api/v1"
PASSWORD = "correct-horse-battery-9"


@pytest.fixture(autouse=True)
def account():
    User.objects.create_user("a@example.com", "alice", PASSWORD)


def start_anonymous_session(client):
    """Give the client a session id before login, like one planted by an attacker."""
    session = client.session
    session["planted"] = "x"
    session.save()
    return client.cookies["sessionid"].value


def log_in(client):
    token = client.get(f"{API}/auth/session").cookies["csrftoken"].value
    return client.post(
        f"{API}/auth/login",
        {"email": "a@example.com", "password": PASSWORD},
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )


def test_session_id_changes_on_login():
    client = Client(enforce_csrf_checks=True)
    before = start_anonymous_session(client)
    assert log_in(client).status_code == 200
    after = client.cookies["sessionid"].value
    assert after != before


def test_session_id_changes_when_the_same_user_signs_in_again():
    client = Client(enforce_csrf_checks=True)
    assert log_in(client).status_code == 200
    first = client.cookies["sessionid"].value
    assert log_in(client).status_code == 200
    second = client.cookies["sessionid"].value
    assert second != first
    assert client.get(f"{API}/auth/session").status_code == 200

    replay = Client()
    replay.cookies["sessionid"] = first
    assert replay.get(f"{API}/auth/session").status_code == 401


def test_session_id_from_before_login_does_not_authenticate():
    client = Client(enforce_csrf_checks=True)
    before = start_anonymous_session(client)
    log_in(client)

    attacker = Client()
    attacker.cookies["sessionid"] = before
    assert attacker.get(f"{API}/auth/session").status_code == 401
    assert client.get(f"{API}/auth/session").status_code == 200


def test_failed_login_does_not_rotate_or_authenticate():
    client = Client(enforce_csrf_checks=True)
    before = start_anonymous_session(client)
    token = client.get(f"{API}/auth/session").cookies["csrftoken"].value
    response = client.post(
        f"{API}/auth/login",
        {"email": "a@example.com", "password": "wrong-password-1"},
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert response.status_code == 401
    assert client.cookies["sessionid"].value == before
    assert client.get(f"{API}/auth/session").status_code == 401


def test_logout_ends_the_old_session_id():
    client = Client(enforce_csrf_checks=True)
    log_in(client)
    signed_in = client.cookies["sessionid"].value
    token = client.cookies["csrftoken"].value
    assert client.post(f"{API}/auth/logout", HTTP_X_CSRFTOKEN=token).status_code == 204

    replay = Client()
    replay.cookies["sessionid"] = signed_in
    assert replay.get(f"{API}/auth/session").status_code == 401
