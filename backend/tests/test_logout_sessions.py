"""Signing out ends only the session it is sent from, and nothing works on it afterwards."""

import json

import pytest
from django.test import Client

from modules.accounts.models import User

pytestmark = pytest.mark.django_db
API = "/api/v1"
EMAIL = "me@example.com"
PASSWORD = "a-long-test-password"


@pytest.fixture(autouse=True)
def account():
    return User.objects.create_user(EMAIL, "me", PASSWORD)


def _browser(password=PASSWORD):
    client = Client()
    response = client.post(
        f"{API}/auth/login",
        {"email": EMAIL, "password": password},
        content_type="application/json",
    )
    assert response.status_code == 200
    return client


def test_logout_in_one_browser_keeps_the_other_signed_in():
    first, second = _browser(), _browser()

    assert first.post(f"{API}/auth/logout").status_code == 204

    assert first.get(f"{API}/me").status_code == 401
    assert second.get(f"{API}/me").status_code == 200


def test_after_logout_profile_and_password_endpoints_refuse():
    client = _browser()
    client.post(f"{API}/auth/logout")

    patch = client.patch(f"{API}/me", json.dumps({"name": "X"}), content_type="application/json")
    change = client.post(
        f"{API}/me/password",
        json.dumps({"current_password": PASSWORD, "new_password": "a-brand-new-passphrase"}),
        content_type="application/json",
    )

    assert patch.status_code == 401
    assert change.status_code == 401
    user = User.objects.get(email=EMAIL)
    assert user.name == ""
    assert user.check_password(PASSWORD)


def test_logout_without_a_session_is_refused():
    assert Client().post(f"{API}/auth/logout").status_code == 401


def test_sign_back_in_after_a_password_change_signed_you_out():
    changer, other = _browser(), _browser()
    changer.post(
        f"{API}/me/password",
        json.dumps({"current_password": PASSWORD, "new_password": "a-brand-new-passphrase"}),
        content_type="application/json",
    )
    assert other.get(f"{API}/me").status_code == 401

    response = other.post(
        f"{API}/auth/login",
        {"email": EMAIL, "password": "a-brand-new-passphrase"},
        content_type="application/json",
    )

    assert response.status_code == 200
    assert other.get(f"{API}/me").status_code == 200
