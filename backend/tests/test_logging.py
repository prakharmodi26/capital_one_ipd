import json
import logging
import sys

from django.http import HttpResponse
from django.test import RequestFactory

from shared.api.request_id import RequestIdMiddleware, get_request_id
from shared.logging import JsonFormatter, RequestIdFilter


def _format(**extra):
    record = logging.makeLogRecord(
        {"name": "demo", "levelname": "INFO", "msg": "hello %s", "args": ("world",), **extra}
    )
    return json.loads(JsonFormatter().format(record))


def test_log_line_is_json_with_core_fields():
    entry = _format()
    assert entry["level"] == "INFO"
    assert entry["logger"] == "demo"
    assert entry["message"] == "hello world"
    assert entry["timestamp"].endswith("+00:00")  # UTC


def test_extra_fields_are_included():
    entry = _format(submission_id="abc")
    assert entry["submission_id"] == "abc"


def test_exceptions_are_included():
    try:
        raise ValueError("boom")
    except ValueError:
        record = logging.makeLogRecord({"msg": "failed", "exc_info": sys.exc_info()})
    entry = json.loads(JsonFormatter().format(record))
    assert "ValueError: boom" in entry["exception"]


def test_request_id_is_available_during_a_request_and_cleared_after():
    seen = {}

    def view(request):
        seen["id"] = get_request_id()
        return HttpResponse()

    response = RequestIdMiddleware(view)(RequestFactory().get("/"))

    assert seen["id"] == response["X-Request-ID"]
    assert get_request_id() is None


def test_filter_stamps_current_request_id_on_records():
    seen = {}

    def view(request):
        record = logging.makeLogRecord({"msg": "inside"})
        RequestIdFilter().filter(record)
        seen["entry"] = json.loads(JsonFormatter().format(record))
        return HttpResponse()

    response = RequestIdMiddleware(view)(RequestFactory().get("/"))

    assert seen["entry"]["request_id"] == response["X-Request-ID"]


def test_filter_falls_back_to_the_request_on_the_record():
    # Django's own "Unauthorized: ..." warning is logged after the middleware
    # has finished, but it carries the request object.
    request = RequestFactory().get("/")
    request.request_id = "abc-123"
    record = logging.makeLogRecord({"msg": "Unauthorized", "request": request})

    RequestIdFilter().filter(record)

    assert record.request_id == "abc-123"


def test_workers_configure_logging_from_the_project_settings(monkeypatch, settings):
    from celery.signals import setup_logging

    import config.celery

    applied = []
    monkeypatch.setattr(config.celery, "dictConfig", applied.append)
    setup_logging.send(sender=None)
    assert applied == [settings.LOGGING]
