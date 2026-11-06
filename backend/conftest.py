import fakeredis
import pytest


@pytest.fixture(autouse=True)
def isolated_cache(settings, monkeypatch):
    """Tests use an in-process cache and an in-process model-call cap, so they need no Redis
    and never share counters (or slots) with each other or with a Redis running locally."""
    from shared import model_cap

    fake = fakeredis.FakeRedis(server=fakeredis.FakeServer(), decode_responses=True)
    monkeypatch.setattr(model_cap, "_client", lambda: fake)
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


@pytest.fixture
def slots_in_use():
    """Counts the model-call slots held right now, as an operator would: remove the expired
    members, then count the rest."""
    from shared import model_cap

    def count():
        client = model_cap._client()
        client.zremrangebyscore(model_cap.SLOTS_KEY, "-inf", model_cap._server_time(client))
        return client.zcard(model_cap.SLOTS_KEY)

    return count
