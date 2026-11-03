"""Sign-in rate limits. conftest.py sets 3 failures per email+IP and 6 per IP per window."""

import types

import pytest
from django.core.cache import cache
from django.test import Client

from modules.accounts.models import User
from shared.api import login_throttle

pytestmark = pytest.mark.django_db
LOGIN = "/api/v1/auth/login"
PASSWORD = "correct-horse-battery-9"


@pytest.fixture(autouse=True)
def accounts():
    User.objects.create_user("a@example.com", "alice", PASSWORD)
    User.objects.create_user("b@example.com", "bob", PASSWORD)


@pytest.fixture
def frozen_clock(monkeypatch):
    """Freeze the throttle's clock so the "available in N seconds" suffix is stable."""
    monkeypatch.setattr(login_throttle, "time", types.SimpleNamespace(time=lambda: 1_000_000.0))


def attempt(client, email="a@example.com", password="wrong-password-1", ip="10.0.0.1"):
    return client.post(
        LOGIN,
        {"email": email, "password": password},
        content_type="application/json",
        REMOTE_ADDR=ip,
    )


def test_repeated_failures_are_rate_limited():
    client = Client()
    assert [attempt(client).status_code for _ in range(3)] == [401, 401, 401]
    response = attempt(client)
    assert response.status_code == 429
    body = response.json()["error"]
    assert body["code"] == "RATE_LIMITED"
    assert 1 <= int(response["Retry-After"]) <= 60


def test_correct_password_is_refused_while_limited():
    client = Client()
    for _ in range(3):
        attempt(client)
    response = attempt(client, password=PASSWORD)
    assert response.status_code == 429
    assert "sessionid" not in client.cookies


def test_message_does_not_reveal_whether_the_account_exists(frozen_clock):
    client = Client()
    for _ in range(3):
        attempt(client, email="nobody@example.com")
    limited = attempt(client, email="nobody@example.com")
    for _ in range(3):
        attempt(client, email="a@example.com", ip="10.0.0.2")
    real = attempt(client, email="a@example.com", ip="10.0.0.2")
    assert limited.status_code == real.status_code == 429
    assert limited.json()["error"]["message"] == real.json()["error"]["message"]


def test_other_accounts_and_other_ips_are_not_blocked():
    client = Client()
    for _ in range(3):
        attempt(client)
    assert attempt(client).status_code == 429
    assert attempt(client, email="b@example.com").status_code == 401
    assert attempt(client, ip="10.0.0.2").status_code == 401
    assert attempt(client, ip="10.0.0.2", password=PASSWORD).status_code == 200


def test_ip_limit_applies_across_different_emails():
    client = Client()
    emails = ["a@example.com", "b@example.com", "c@example.com"]
    for email in emails + emails:  # 2 failures each: under the per-account limit of 3
        assert attempt(client, email=email).status_code == 401
    assert attempt(client, email="d@example.com").status_code == 429


def test_ip_limit_never_blocks_a_correct_password():
    """Behind a proxy every browser shares one address, so a correct password must still work."""
    client = Client()
    emails = ["a@example.com", "b@example.com", "c@example.com"]
    for email in emails + emails:
        attempt(client, email=email)
    assert attempt(client, email="d@example.com").status_code == 429  # IP is over its limit
    response = attempt(client, email="b@example.com", password=PASSWORD)
    assert response.status_code == 200
    assert "sessionid" in client.cookies


def test_failures_over_the_ip_limit_still_count_against_the_account():
    client = Client()
    emails = ["a@example.com", "b@example.com", "c@example.com"]
    for email in emails + emails:  # IP reaches its limit; each account has 2 failures
        attempt(client, email=email)
    assert attempt(client).status_code == 429  # third failure for a@example.com
    response = attempt(client, password=PASSWORD)
    assert response.status_code == 429
    assert "sessionid" not in client.cookies


def test_wrong_password_over_the_ip_limit_looks_the_same_for_any_email(frozen_clock):
    client = Client()
    emails = ["a@example.com", "b@example.com", "c@example.com"]
    for email in emails + emails:
        attempt(client, email=email)
    known = attempt(client, email="a@example.com")
    unknown = attempt(client, email="nobody@example.com")
    assert known.status_code == unknown.status_code == 429
    assert known.json()["error"]["message"] == unknown.json()["error"]["message"]


def test_successful_login_resets_the_account_counter():
    client = Client()
    attempt(client)
    attempt(client)
    assert attempt(client, password=PASSWORD).status_code == 200
    other = Client()
    assert [attempt(other).status_code for _ in range(3)] == [401, 401, 401]
    assert attempt(other).status_code == 429


def test_email_case_does_not_bypass_the_limit():
    client = Client()
    for email in ["a@example.com", "A@Example.com", "A@EXAMPLE.COM"]:
        attempt(client, email=email)
    assert attempt(client, email="a@example.com").status_code == 429


def test_invalid_requests_are_not_counted():
    client = Client()
    for _ in range(5):
        bad = client.post(LOGIN, {"email": "not-an-email"}, content_type="application/json")
        assert bad.status_code == 400
    assert attempt(client).status_code == 401


def test_no_email_is_stored_in_the_cache():
    attempt(Client())
    stored = " ".join(str(k) for k in cache._cache)  # LocMem keys
    assert "a@example.com" not in stored


def test_limiter_fails_open_when_the_cache_is_down(monkeypatch):
    def boom(*args, **kwargs):
        raise ConnectionError("redis down")

    monkeypatch.setattr(login_throttle.cache, "get", boom)
    monkeypatch.setattr(login_throttle.cache, "add", boom)
    client = Client()
    assert attempt(client).status_code == 401
    assert attempt(client, password=PASSWORD).status_code == 200
