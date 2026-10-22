import pytest
from django.test import Client

from modules.accounts.models import User

pytestmark = pytest.mark.django_db
LOGIN = "/api/v1/auth/login"
PASSWORD = "correct-horse-battery-9"


@pytest.fixture(autouse=True)
def account():
    User.objects.create_user("a@example.com", "alice", PASSWORD)


def post_login(client, **extra):
    return client.post(
        LOGIN,
        {"email": "a@example.com", "password": PASSWORD},
        content_type="application/json",
        **extra,
    )


def test_login_without_csrf_token_is_rejected():
    client = Client(enforce_csrf_checks=True)
    response = post_login(client)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"
    assert "sessionid" not in client.cookies


def test_login_with_wrong_csrf_token_is_rejected():
    client = Client(enforce_csrf_checks=True)
    client.get("/api/v1/auth/session")  # sets the real csrftoken cookie
    assert post_login(client, HTTP_X_CSRFTOKEN="not-the-token").status_code == 403


def test_login_with_valid_csrf_token_succeeds():
    client = Client(enforce_csrf_checks=True)
    token = client.get("/api/v1/auth/session").cookies["csrftoken"].value
    response = post_login(client, HTTP_X_CSRFTOKEN=token)
    assert response.status_code == 200
    assert "sessionid" in client.cookies


def test_bad_credentials_with_valid_token_are_still_401():
    client = Client(enforce_csrf_checks=True)
    token = client.get("/api/v1/auth/session").cookies["csrftoken"].value
    response = client.post(
        LOGIN,
        {"email": "a@example.com", "password": "wrong-password-1"},
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_CREDENTIALS"
