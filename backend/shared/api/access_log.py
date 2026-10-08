import logging
import time

logger = logging.getLogger("access")


class AccessLogMiddleware:
    """Write one log line per request: what was called, the result, and how long it took.

    It logs the path without the query string and never logs headers, cookies
    or bodies, so nothing sensitive ends up in the line.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        start = time.perf_counter()
        response = self.get_response(request)
        duration_ms = round((time.perf_counter() - start) * 1000, 1)

        status = response.status_code
        if status >= 500:
            level = logging.ERROR
        elif status >= 400:
            level = logging.WARNING
        else:
            level = logging.INFO

        match = getattr(request, "resolver_match", None)
        logger.log(
            level,
            "request finished",
            extra={
                "method": request.method,
                "path": request.path,
                "route": match.route if match else None,
                "status": status,
                "duration_ms": duration_ms,
                "user_id": _user_id(request),
            },
        )
        return response


def _user_id(request):
    # Looking up the user can touch the session table. If the database is down,
    # log without a user ID rather than turn the response into a 500.
    try:
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            return None
        return getattr(user, "id", None)
    except Exception:
        return None
