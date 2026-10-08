"""Structured (JSON) logging for the API and workers.

Every log line is one JSON object on stdout, so Docker and any log tool can
parse it without regexes.
"""

import json
import logging
from datetime import UTC, datetime

from shared.api.request_id import get_request_id

# Attributes every LogRecord has. Anything else on a record came from
# `extra={...}` and should be included in the JSON output.
_STANDARD_ATTRS = set(vars(logging.makeLogRecord({}))) | {"message", "asctime"}


class JsonFormatter(logging.Formatter):
    def format(self, record):
        entry = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key, value in vars(record).items():
            if key not in _STANDARD_ATTRS and not key.startswith("_"):
                entry[key] = value
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


class RequestIdFilter(logging.Filter):
    """Stamp the current request ID onto every log record.

    A request_id passed explicitly with `extra=` wins over the current one.
    Django logs 4xx/5xx responses after the middleware has finished, so for
    those records the ID is read from the request attached to the record.
    """

    def filter(self, record):
        if getattr(record, "request_id", None) is None:
            request = getattr(record, "request", None)
            record.request_id = get_request_id() or getattr(request, "request_id", None)
        return True
