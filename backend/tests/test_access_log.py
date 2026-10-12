import logging

import pytest
from django.http import HttpResponse
from django.test import Client, RequestFactory

from shared.api.access_log import AccessLogMiddleware


class _User:
    is_authenticated = True
    id = "user-123"


def _run(status, user=None, path="/api/v1/thing?secret=abc"):
    def view(request):
        if user is not None:
            request.user = user
        return HttpResponse(status=status)

    request = RequestFactory().get(path)
    return AccessLogMiddleware(view)(request)


def _access_records(caplog):
    return [r for r in caplog.records if r.name == "access"]


def test_logs_one_line_per_request_with_the_basics(caplog):
    caplog.set_level(logging.INFO, logger="access")

    _run(200, user=_User())

    [record] = _access_records(caplog)
    assert record.levelno == logging.INFO
    assert record.method == "GET"
    assert record.path == "/api/v1/thing"  # query string left out
    assert record.status == 200
    assert record.user_id == "user-123"
    assert record.duration_ms >= 0


def test_level_follows_the_status_code(caplog):
    caplog.set_level(logging.INFO, logger="access")

    _run(404)
    _run(500)

    levels = [r.levelno for r in _access_records(caplog)]
    assert levels == [logging.WARNING, logging.ERROR]


def test_anonymous_request_has_no_user_id(caplog):
    caplog.set_level(logging.INFO, logger="access")

    _run(200)

    [record] = _access_records(caplog)
    assert record.user_id is None


@pytest.mark.django_db
def test_real_request_is_logged_with_its_request_id(caplog):
    caplog.set_level(logging.INFO, logger="access")

    response = Client().get("/api/v1/health")

    [record] = _access_records(caplog)
    assert record.route == "api/v1/health"
    assert record.status == 200
    assert record.request_id == response["X-Request-ID"]


def test_user_lookup_failure_does_not_break_the_request(caplog):
    class _BrokenUser:
        @property
        def is_authenticated(self):
            raise RuntimeError("database is down")

    caplog.set_level(logging.INFO, logger="access")

    response = _run(200, user=_BrokenUser())

    assert response.status_code == 200
    [record] = _access_records(caplog)
    assert record.user_id is None
