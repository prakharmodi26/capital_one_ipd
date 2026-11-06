"""Upload rate limits, per signed-in user (ADR 0014).

Two limits count in the shared cache, each in a fixed window that starts at the first request:

- `live`: live uploads plus Retry presses on one failed photo (`POST /submissions` and
  `POST /analysis-runs/{id}/retry`), 30 per minute by default;
- `batch`: photo uploads into a batch (`POST /batches/{id}/uploads`), 600 per minute.

Every request counts when it arrives, whatever its outcome, so a client cannot probe for free.
Over the limit the request is refused with 429 `RATE_LIMITED` and a `Retry-After` header that
says how long the window has left. Like the sign-in limiter (`login_throttle.py`), it fails
open and logs a warning when the cache is unreachable: a Redis outage must not stop uploads.
"""

import logging
import math
import time

from django.conf import settings
from django.core.cache import cache
from rest_framework.exceptions import Throttled

logger = logging.getLogger(__name__)

LIVE = "live"
BATCH = "batch"
MESSAGES = {
    LIVE: "Too many uploads. Try again shortly.",
    BATCH: "Too many batch uploads. Try again shortly.",
}


def enforce_upload_limit(user, scope: str) -> None:
    """Count one request of `user` against `scope`. Raises Throttled over the limit."""
    config = settings.UPLOAD_THROTTLE
    window = config["window_seconds"]
    maximum = config[f"{scope}_limit"]
    key = f"upload_rate:{scope}:{user.pk}"
    try:
        if cache.add(key, 0, window):
            cache.set(f"{key}:started", time.time(), window)
        try:
            used = cache.incr(key)
        except ValueError:  # the window expired between add and incr
            cache.set(key, 1, window)
            used = 1
        if used <= maximum:
            return
        started = cache.get(f"{key}:started")
    except Exception:
        logger.warning("Upload rate limit skipped: cache unavailable", exc_info=True)
        return
    remaining = window - (time.time() - started) if started else window
    raise Throttled(wait=math.ceil(max(remaining, 1)), detail=MESSAGES[scope])
