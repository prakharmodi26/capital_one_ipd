"""The shared cap on concurrent model calls (ADR 0012).

Every call to the vision model takes one slot here, whoever makes it: the analysis worker,
answer-card generation and the admin guideline test. The cap protects the model's latency and
fairness between callers; it is Alignly's own limit, not a property of one model.

The slots are Redis sorted sets. A member is one running call and its score is the time the
slot expires, so a holder that dies (a crashed worker, a lost connection) frees its slot on
its own once that time passes. One set holds every call and is kept within the cap. A second
set holds the calls that are not live and is kept within the cap less the live reserve, so
those calls share the slots outside the reserve and live calls never shrink that share.

Redis is transient coordination. If it cannot be reached the call goes ahead without a slot
and a warning is logged: Redis is also the Celery broker, so only tries already running and
guideline tests can call the model then, and worker concurrency still bounds the load.
"""

import logging
import random
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from enum import StrEnum
from functools import lru_cache

import redis
from django.conf import settings

logger = logging.getLogger(__name__)

SLOTS_KEY = "brandphoto:model-call-slots"
# The slots of the calls that are not live, a subset of SLOTS_KEY.
SHARED_SLOTS_KEY = "brandphoto:model-call-shared-slots"
# How far past the call timeout a slot stays held, so a slow reply is never cut off by expiry.
HOLD_MARGIN_SECONDS = 30
# The pause between tries while the cap is full, picked at random so waiters do not move in step.
POLL_PAUSE_SECONDS = (0.05, 0.15)


class CallOrigin(StrEnum):
    """Who is calling the model. Only live calls may use the live reserve."""

    LIVE = "live"
    BATCH = "batch"
    CARD_GENERATION = "card_generation"
    GUIDELINE_TEST = "guideline_test"


class NoFreeSlot(Exception):
    """The cap stayed full for the whole wait."""


@lru_cache(maxsize=1)
def _client() -> redis.Redis:
    # Short timeouts: a Redis outage must cost a model call a moment, not hang it.
    return redis.Redis.from_url(
        settings.REDIS_URL, socket_connect_timeout=1, socket_timeout=2, decode_responses=True
    )


def _server_time(client: redis.Redis) -> float:
    seconds, microseconds = client.time()
    return seconds + microseconds / 1_000_000


def _limits(origin: CallOrigin) -> dict[str, int]:
    """The sets this origin's slot joins, each with the most members it may have: every call
    joins the set of all slots, kept within the cap, and a call that is not live also joins the
    shared set, kept within the cap less the live reserve."""
    cap = settings.MODEL_CALL_CAP
    if origin == CallOrigin.LIVE:
        return {SLOTS_KEY: cap}
    return {SLOTS_KEY: cap, SHARED_SLOTS_KEY: cap - settings.MODEL_CALL_LIVE_RESERVE}


def _try_acquire(
    client: redis.Redis, token: str, origin: CallOrigin, hold_seconds: float
) -> int | None:
    """Take a slot if every count, with this call, stays within its limit. Returns the slots
    in use afterwards, or None when there is no free slot for this origin.

    The call adds itself first and then counts, so two callers racing for the last slot cannot
    both get it. They may both back off; they simply try again a moment later.
    """
    limits = _limits(origin)
    now = _server_time(client)
    pipe = client.pipeline(transaction=True)
    for key in (SLOTS_KEY, SHARED_SLOTS_KEY):
        pipe.zremrangebyscore(key, "-inf", now)  # expired slots belong to dead holders
    for key in limits:
        pipe.zadd(key, {token: now + hold_seconds})
    for key in limits:
        pipe.zcard(key)
    counts = pipe.execute()[-len(limits) :]
    if all(count <= limit for count, limit in zip(counts, limits.values(), strict=True)):
        return counts[0]
    _release(client, token)
    return None


def _release(client: redis.Redis, token: str) -> None:
    pipe = client.pipeline(transaction=True)
    for key in (SLOTS_KEY, SHARED_SLOTS_KEY):
        pipe.zrem(key, token)
    pipe.execute()


def _wait_seconds(origin: CallOrigin) -> float:
    if origin == CallOrigin.GUIDELINE_TEST:
        return settings.MODEL_CALL_TEST_WAIT_SECONDS
    return settings.MODEL_CALL_WAIT_SECONDS


def _acquire(
    client: redis.Redis,
    token: str,
    origin: CallOrigin,
    hold_seconds: float,
    wait_seconds: float,
    sleep: Callable[[float], None],
) -> int:
    deadline = time.monotonic() + wait_seconds
    while True:
        in_use = _try_acquire(client, token, origin, hold_seconds)
        if in_use is not None:
            return in_use
        if time.monotonic() >= deadline:
            raise NoFreeSlot
        sleep(random.uniform(*POLL_PAUSE_SECONDS))


@contextmanager
def model_slot(
    origin: CallOrigin,
    *,
    timeout: float,
    sleep: Callable[[float], None] = time.sleep,
) -> Iterator[None]:
    """Hold one model-call slot for the duration of the block, which is the HTTP call only.

    Waits while the cap is full, for at most the origin's wait setting, then raises
    `NoFreeSlot`. `timeout` is the call's own timeout; the slot expires a margin after it if
    the holder dies before releasing it.
    """
    token = uuid.uuid4().hex
    started = time.monotonic()
    client = None
    try:
        client = _client()
        in_use = _acquire(
            client, token, origin, timeout + HOLD_MARGIN_SECONDS, _wait_seconds(origin), sleep
        )
    except redis.RedisError:
        client = None
    if client is None:
        logger.warning(
            "Model call cap unavailable; calling without a slot", extra={"origin": origin.value}
        )
        yield
        return
    logger.info(
        "Model slot taken",
        extra={
            "origin": origin.value,
            "slots_in_use": in_use,
            "slot_cap": settings.MODEL_CALL_CAP,
            "waited_ms": round((time.monotonic() - started) * 1000),
        },
    )
    try:
        yield
    finally:
        try:
            _release(client, token)
        except redis.RedisError:
            # The slot expires on its own.
            logger.warning(
                "Model slot not released; it will expire", extra={"origin": origin.value}
            )
