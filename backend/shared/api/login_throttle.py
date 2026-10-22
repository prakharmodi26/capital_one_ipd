"""Sign-in rate limiting.

Counts failed sign-ins in the shared cache, per email+client IP and per client
IP, in a fixed window that starts at the first failure. Over the limit, sign-in
answers 429 even for a correct password, so a guesser gains nothing from
continuing. A successful sign-in clears that email+IP counter. The email is
hashed, so no address is stored in the cache.

If the cache is unreachable the limiter fails open and logs a warning: a Redis
outage must not lock every user out of the application.
"""

import hashlib
import logging
import math
import time

from django.conf import settings
from django.core.cache import cache
from rest_framework.exceptions import Throttled

logger = logging.getLogger(__name__)

MESSAGE = "Too many sign-in attempts. Try again later."


def client_ip(request):
    # REMOTE_ADDR only: X-Forwarded-For is client-controlled unless a trusted proxy
    # sets it. Revisit with the production deployment's proxy setup.
    return request.META.get("REMOTE_ADDR") or "unknown"


class LoginThrottle:
    def __init__(self, request, email):
        ip = client_ip(request)
        digest = hashlib.sha256(f"{email.lower()}|{ip}".encode()).hexdigest()
        config = settings.LOGIN_THROTTLE
        self.window = config["window_seconds"]
        # (cache key, maximum failures)
        self.limits = [
            (f"login_fail:account:{digest}", config["max_failures_per_account"]),
            (f"login_fail:ip:{ip}", config["max_failures_per_ip"]),
        ]

    def check(self):
        """Raise Throttled when a limit is already reached."""
        wait = 0
        try:
            for key, maximum in self.limits:
                if cache.get(key, 0) >= maximum:
                    started = cache.get(f"{key}:started")
                    remaining = self.window - (time.time() - started) if started else self.window
                    wait = max(wait, math.ceil(max(remaining, 1)))
        except Exception:
            logger.warning("Sign-in rate limit check skipped: cache unavailable", exc_info=True)
            return
        if wait:
            raise Throttled(wait=wait, detail=MESSAGE)

    def record_failure(self):
        try:
            for key, _ in self.limits:
                if cache.add(key, 0, self.window):
                    cache.set(f"{key}:started", time.time(), self.window)
                try:
                    cache.incr(key)
                except ValueError:  # the window expired between add and incr
                    cache.set(key, 1, self.window)
        except Exception:
            logger.warning("Sign-in failure not counted: cache unavailable", exc_info=True)

    def clear(self):
        """Reset the email+IP counter after a successful sign-in (the IP counter keeps running)."""
        key = self.limits[0][0]
        try:
            cache.delete_many([key, f"{key}:started"])
        except Exception:
            logger.warning("Sign-in counter not cleared: cache unavailable", exc_info=True)
