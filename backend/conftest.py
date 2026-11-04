import pytest


@pytest.fixture(autouse=True)
def isolated_cache(settings):
    """Tests use an in-process cache, so they need no Redis and never share counters."""
    from django.core.cache import cache

    from shared.storage import MemoryStorage

    settings.CACHES = {
        "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    }
    # Tests never touch MinIO: stored files go to an in-process dict.
    settings.STORAGE_BACKEND = "memory"
    MemoryStorage.objects.clear()
    settings.LOGIN_THROTTLE = {
        "max_failures_per_account": 3,
        "max_failures_per_ip": 6,
        "window_seconds": 60,
    }
    cache.clear()
    yield
    cache.clear()
    MemoryStorage.objects.clear()
