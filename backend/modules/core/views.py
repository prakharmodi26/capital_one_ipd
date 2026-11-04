import logging

from django.db import DatabaseError, connections
from django.http import JsonResponse

from shared.storage import StorageUnavailable, get_storage

logger = logging.getLogger(__name__)


def health(request):
    """Liveness: the process is up. Checks nothing else."""
    return JsonResponse({"status": "ok"})


def ready(request):
    """Readiness: the app can serve real traffic because its dependencies answer."""
    checks = {"database": _check_database(), "storage": _check_storage()}
    all_ok = all(result == "ok" for result in checks.values())
    return JsonResponse(
        {"status": "ok" if all_ok else "unavailable", "checks": checks},
        status=200 if all_ok else 503,
    )


def _check_database():
    try:
        with connections["default"].cursor() as cursor:
            cursor.execute("SELECT 1")
    except DatabaseError:
        logger.exception("Readiness check failed", extra={"check": "database"})
        return "error"
    return "ok"


def _check_storage():
    try:
        get_storage().check()
    except StorageUnavailable:
        return "error"  # the storage adapter already logged the safe reason
    return "ok"
