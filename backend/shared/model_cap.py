"""The shared cap on concurrent model calls (ADR 0012).

Every call to the vision model takes one slot here, whoever makes it: the analysis worker,
answer-card generation and the admin guideline test. The cap protects the model's latency and
fairness between callers; it is Alignly's own limit, not a property of one model.

The slots are a Redis sorted set. A member is one running call and its score is the time the
slot expires, so a holder that dies (a crashed worker, a lost connection) frees its slot on
its own once that time passes. Batch calls may take a slot only while more than the live
reserve is free; every other call may take any free slot.

Redis is transient coordination. If it cannot be reached the call goes ahead without a slot
and a warning is logged: worker concurrency still bounds the load.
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
# How far past the call timeout a slot stays held, so a slow reply is never cut off by expiry.
HOLD_MARGIN_SECONDS = 30
# The pause between tries while the cap is full, picked at random so waiters do not move in step.
POLL_PAUSE_SECONDS = (0.05, 0.15)


class CallOrigin(StrEnum):
    """Who is calling the model. Only batch calls give way to the live reserve."""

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


def _limit(origin: CallOrigin) -> int:
    """The most slots in use for this origin to be allowed in: the cap, less the live reserve
    for batch calls."""
    cap = settings.MODEL_CALL_CAP
    return cap - settings.MODEL_CALL_LIVE_RESERVE if origin == CallOrigin.BATCH else cap


def _try_acquire(client: redis.Redis, token: str, limit: int, hold_seconds: float) -> int | None:
    """Take a slot if the count, with this call, stays within `limit`. Returns the slots in
    use afterwards, or None when the cap is full.

    The call adds itself first and then counts, so two callers racing for the last slot cannot
    both get it. They may both back off; they simply try again a moment later.
    """
    now = _server_time(client)
    pipe = client.pipeline(transaction=True)
    pipe.zremrangebyscore(SLOTS_KEY, "-inf", now)  # expired slots belong to dead holders
    pipe.zadd(SLOTS_KEY, {token: now + hold_seconds})
    pipe.zcard(SLOTS_KEY)
    in_use = pipe.execute()[-1]
    if in_use <= limit:
        return in_use
    client.zrem(SLOTS_KEY, token)
    return None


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
        in_use = _try_acquire(client, token, _limit(origin), hold_seconds)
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
            client.zrem(SLOTS_KEY, token)
        except redis.RedisError:
            # The slot expires on its own.
            logger.warning(
                "Model slot not released; it will expire", extra={"origin": origin.value}
            )


def slots_in_use() -> int | None:
    """How many slots are held right now, or None when Redis cannot be reached."""
    try:
        client = _client()
        client.zremrangebyscore(SLOTS_KEY, "-inf", _server_time(client))
        return client.zcard(SLOTS_KEY)
    except redis.RedisError:
        return None
