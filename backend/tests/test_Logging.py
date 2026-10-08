import json
import logging
import sys

from shared.logging import JsonFormatter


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
