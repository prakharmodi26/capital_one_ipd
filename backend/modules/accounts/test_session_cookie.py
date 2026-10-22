"""The session cookie flags and lifetime required by docs/SECURITY_AND_PERMISSIONS.md."""

import pytest
from django.test import Client

from modules.accounts.models import User

pytestmark = pytest.mark.django_db
API = "/api/v1"
PASSWORD = "correct-horse-battery-9"


@pytest.fixture(autouse=True)
def account():
    User.objects.create_user("a@example.com", "alice", PASSWORD)


def sign_in():
    client = Client()
    response = client.post(
        f"{API}/auth/login",
        {"email": "a@example.com", "password": PASSWORD},
        content_type="application/json",
    )
    assert response.status_code == 200
    return client.cookies["sessionid"]


def test_session_cookie_is_secure_httponly_and_samesite():
    cookie = sign_in()
    assert cookie["secure"] is True
    assert cookie["httponly"] is True
    assert cookie["samesite"] == "Lax"


def test_session_cookie_expires_after_the_configured_lifetime(settings):
    settings.SESSION_COOKIE_AGE = 1234
    assert sign_in()["max-age"] == 1234


def test_local_development_over_http_gets_a_non_secure_cookie(settings):
    # DEBUG=true in backend/.env turns Secure off so the cookie works on http://localhost.
    settings.SESSION_COOKIE_SECURE = False
    assert sign_in()["secure"] == ""


def test_logout_deletes_the_session_cookie():
    client = Client()
    client.post(
        f"{API}/auth/login",
        {"email": "a@example.com", "password": PASSWORD},
        content_type="application/json",
    )
    response = client.post(f"{API}/auth/logout")
    assert response.status_code == 204
    assert response.cookies["sessionid"]["max-age"] == 0
