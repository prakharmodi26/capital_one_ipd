"""Structured (JSON) logging for the API and workers.

Every log line is one JSON object on stdout, so Docker and any log tool can
parse it without regexes.
"""

import json
import logging
from datetime import UTC, datetime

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
