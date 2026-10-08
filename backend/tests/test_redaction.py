import json
import logging

import pytest
from django.test import Client, RequestFactory

from shared.logging import REDACTED, JsonFormatter


def _format(**extra):
    record = logging.makeLogRecord({"name": "demo", "msg": "hello", **extra})
    return json.loads(JsonFormatter().format(record))


def test_sensitive_fields_are_redacted():
    entry = _format(password="hunter2", csrftoken="abc", Authorization="Bearer x")

    assert entry["password"] == REDACTED
    assert entry["csrftoken"] == REDACTED
    assert entry["Authorization"] == REDACTED


def test_nested_sensitive_fields_are_redacted():
    entry = _format(payload={"email": "a@example.com", "new_password": "hunter2"})

    assert entry["payload"] == {"email": "a@example.com", "new_password": REDACTED}


def test_ordinary_fields_are_kept():
    entry = _format(user_id="u1", status=200, submission_id="s1")

    assert entry["user_id"] == "u1"
    assert entry["status"] == 200
    assert entry["submission_id"] == "s1"


def test_django_request_object_is_left_out():
    request = RequestFactory().get("/api/v1/thing?token=abc")
    entry = _format(request=request)

    assert "request" not in entry
    assert "abc" not in json.dumps(entry)


@pytest.mark.django_db
def test_failed_login_never_logs_the_password(caplog):
    caplog.set_level(logging.DEBUG)

    Client().post(
        "/api/v1/auth/login",
        {"email": "user@example.com", "password": "not-the-real-one-123"},
        content_type="application/json",
    )

    output = "\n".join(JsonFormatter().format(r) for r in caplog.records)
    assert caplog.records  # the request was logged
    assert "not-the-real-one-123" not in output
