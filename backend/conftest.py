import pytest


@pytest.fixture(autouse=True)
def isolated_cache(settings):
    """Tests use an in-process cache, so they need no Redis and never share counters."""
    from django.core.cache import cache

    settings.CACHES = {
        "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    }
    settings.LOGIN_THROTTLE = {
        "max_failures_per_account": 3,
        "max_failures_per_ip": 6,
        "window_seconds": 60,
    }
    cache.clear()
    yield
    cache.clear()
