"""The shared cap on concurrent model calls (shared/model_cap.py, ADR 0012).

The slots live in Redis; these tests run the real code against fakeredis, with a clock they
control, so expiry after a crash needs no sleeping.
"""

import logging
import threading
import time
from contextlib import ExitStack

import fakeredis
import pytest
import redis

from shared import model_cap
from shared.model_cap import CallOrigin, NoFreeSlot, model_slot


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def advance(self, seconds):
        self.now += seconds


@pytest.fixture
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(model_cap, "_server_time", lambda client: clock.now)
    return clock


@pytest.fixture
def server(monkeypatch, clock):
    """A fresh fake Redis for the cap, with a total of 3 slots and none reserved."""
    fake = fakeredis.FakeRedis(server=fakeredis.FakeServer(), decode_responses=True)
    monkeypatch.setattr(model_cap, "_client", lambda: fake)
    return fake


@pytest.fixture(autouse=True)
def cap_settings(settings):
    settings.MODEL_CALL_CAP = 3
    settings.MODEL_CALL_LIVE_RESERVE = 0
    settings.MODEL_CALL_WAIT_SECONDS = 0  # a full cap fails at once unless a test says otherwise
    settings.MODEL_CALL_TEST_WAIT_SECONDS = 0


def hold(stack, origin=CallOrigin.LIVE, timeout=180):
    stack.enter_context(model_slot(origin, timeout=timeout))


def test_the_cap_limits_slots_in_use(server, slots_in_use):
    with ExitStack() as stack:
        for _ in range(3):
            hold(stack)
        assert slots_in_use() == 3
        with pytest.raises(NoFreeSlot):
            hold(stack)
        assert slots_in_use() == 3  # the refused call left nothing behind


def test_a_released_slot_is_free_again(server, slots_in_use):
    with ExitStack() as stack:
        for _ in range(2):
            hold(stack)
        with model_slot(CallOrigin.LIVE, timeout=180):
            assert slots_in_use() == 3
        assert slots_in_use() == 2
        hold(stack)
        assert slots_in_use() == 3


def test_a_slot_is_released_when_the_call_fails(server, slots_in_use):
    with pytest.raises(RuntimeError), model_slot(CallOrigin.LIVE, timeout=180):
        raise RuntimeError
    assert slots_in_use() == 0


@pytest.mark.parametrize(
    "origin", [CallOrigin.BATCH, CallOrigin.CARD_GENERATION, CallOrigin.GUIDELINE_TEST]
)
def test_calls_other_than_live_leave_the_live_reserve_free(server, settings, slots_in_use, origin):
    settings.MODEL_CALL_CAP = 4
    settings.MODEL_CALL_LIVE_RESERVE = 2
    with ExitStack() as stack:
        hold(stack, CallOrigin.BATCH)
        hold(stack, origin)  # the calls that are not live share the slots outside the reserve
        # Two slots are free, but they are the reserve.
        with pytest.raises(NoFreeSlot):
            hold(stack, origin)
        assert slots_in_use() == 2
        assert slots_in_use(model_cap.SHARED_SLOTS_KEY) == 2  # the refused call left nothing


def test_a_live_call_gets_in_while_the_shared_slots_are_full(server, settings, slots_in_use):
    settings.MODEL_CALL_CAP = 4
    settings.MODEL_CALL_LIVE_RESERVE = 2
    with ExitStack() as stack:
        hold(stack, CallOrigin.BATCH)
        hold(stack, CallOrigin.CARD_GENERATION)
        for _ in range(2):
            hold(stack, CallOrigin.LIVE)
        assert slots_in_use() == 4
        assert slots_in_use(model_cap.SHARED_SLOTS_KEY) == 2
        with pytest.raises(NoFreeSlot):  # nobody gets past the total
            hold(stack, CallOrigin.LIVE)


def test_live_calls_do_not_shrink_the_shared_slots(server, settings, slots_in_use):
    settings.MODEL_CALL_CAP = 4
    settings.MODEL_CALL_LIVE_RESERVE = 2
    with ExitStack() as stack:
        for _ in range(2):
            hold(stack, CallOrigin.LIVE)
        for _ in range(2):
            hold(stack, CallOrigin.BATCH)  # the live calls sit in the reserve, not in the share
        assert slots_in_use() == 4
        assert slots_in_use(model_cap.SHARED_SLOTS_KEY) == 2


def test_live_calls_beyond_the_reserve_still_count_toward_the_total(server, settings, slots_in_use):
    settings.MODEL_CALL_CAP = 4
    settings.MODEL_CALL_LIVE_RESERVE = 2
    with ExitStack() as stack:
        for _ in range(3):
            hold(stack, CallOrigin.LIVE)
        hold(stack, CallOrigin.BATCH)
        # One shared slot is still unused, but the cap is full.
        with pytest.raises(NoFreeSlot):
            hold(stack, CallOrigin.BATCH)
        assert slots_in_use() == 4
        assert slots_in_use(model_cap.SHARED_SLOTS_KEY) == 1


def test_batch_calls_resume_when_a_batch_slot_frees_up(server, settings, slots_in_use):
    settings.MODEL_CALL_CAP = 4
    settings.MODEL_CALL_LIVE_RESERVE = 2
    with ExitStack() as stack:
        hold(stack, CallOrigin.BATCH)
        with model_slot(CallOrigin.BATCH, timeout=180):
            with pytest.raises(NoFreeSlot):
                hold(stack, CallOrigin.BATCH)
        # One batch call finished, so there are 3 free slots: more than the reserve.
        hold(stack, CallOrigin.BATCH)
        assert slots_in_use() == 2


def test_a_slot_expires_by_itself_when_its_holder_dies(server, clock, slots_in_use):
    crashed = []
    for _ in range(3):
        slot = model_slot(CallOrigin.LIVE, timeout=180)
        slot.__enter__()  # taken and never released: the holder died
        crashed.append(slot)
    with pytest.raises(NoFreeSlot):
        model_slot(CallOrigin.LIVE, timeout=180).__enter__()

    clock.advance(180 + model_cap.HOLD_MARGIN_SECONDS - 1)
    assert slots_in_use() == 3  # still within the call timeout plus margin
    clock.advance(2)
    assert slots_in_use() == 0
    with ExitStack() as stack:
        for _ in range(3):
            hold(stack)
        assert slots_in_use() == 3


def test_a_shared_slot_expires_by_itself_when_its_holder_dies(
    server, settings, clock, slots_in_use
):
    settings.MODEL_CALL_CAP = 4
    settings.MODEL_CALL_LIVE_RESERVE = 2
    crashed = []
    for _ in range(2):
        slot = model_slot(CallOrigin.BATCH, timeout=180)
        slot.__enter__()  # taken and never released: the holder died
        crashed.append(slot)
    with pytest.raises(NoFreeSlot):
        model_slot(CallOrigin.BATCH, timeout=180).__enter__()

    clock.advance(180 + model_cap.HOLD_MARGIN_SECONDS + 1)
    assert slots_in_use(model_cap.SHARED_SLOTS_KEY) == 0
    with ExitStack() as stack:
        for _ in range(2):
            hold(stack, CallOrigin.BATCH)
        assert slots_in_use(model_cap.SHARED_SLOTS_KEY) == 2


def test_a_slot_lasts_as_long_as_the_call_timeout_it_was_taken_for(server, clock, slots_in_use):
    slot = model_slot(CallOrigin.LIVE, timeout=600)
    slot.__enter__()
    clock.advance(179 + model_cap.HOLD_MARGIN_SECONDS)
    assert slots_in_use() == 1  # a 600 s answer-card call is not treated as dead after 180 s
    clock.advance(600)
    assert slots_in_use() == 0


def test_a_call_waits_for_a_free_slot(server, settings, slots_in_use):
    settings.MODEL_CALL_WAIT_SECONDS = 10
    with ExitStack() as stack:
        for _ in range(3):
            hold(stack)
        got_it = threading.Event()

        def waiter():
            with model_slot(CallOrigin.LIVE, timeout=180):
                got_it.set()

        thread = threading.Thread(target=waiter)
        thread.start()
        assert not got_it.wait(0.3)  # still waiting while the cap is full
        stack.close()  # the holders finish
        assert got_it.wait(5)
        thread.join()
    assert slots_in_use() == 0


def test_the_guideline_test_waits_only_its_own_bounded_time(server, settings):
    settings.MODEL_CALL_WAIT_SECONDS = 600
    settings.MODEL_CALL_TEST_WAIT_SECONDS = 0.2
    with ExitStack() as stack:
        for _ in range(3):
            hold(stack)
        started = time.monotonic()
        with pytest.raises(NoFreeSlot):
            hold(stack, CallOrigin.GUIDELINE_TEST)
        assert 0.2 <= time.monotonic() - started < 5


def test_concurrent_callers_never_exceed_the_cap(server, settings, slots_in_use):
    settings.MODEL_CALL_WAIT_SECONDS = 30
    inside = 0
    peak = 0
    lock = threading.Lock()

    def worker():
        nonlocal inside, peak
        with model_slot(CallOrigin.LIVE, timeout=180):
            with lock:
                inside += 1
                peak = max(peak, inside)
            time.sleep(0.02)
            with lock:
                inside -= 1

    threads = [threading.Thread(target=worker) for _ in range(24)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert 1 <= peak <= 3
    assert slots_in_use() == 0


def test_taking_a_slot_logs_how_many_are_in_use(server, caplog):
    caplog.set_level(logging.INFO, logger="shared.model_cap")
    with ExitStack() as stack:
        hold(stack)
        hold(stack, CallOrigin.BATCH)
    taken = [r for r in caplog.records if r.getMessage() == "Model slot taken"]
    assert [(r.origin, r.slots_in_use, r.slot_cap) for r in taken] == [
        ("live", 1, 3),
        ("batch", 2, 3),
    ]


def test_the_call_goes_ahead_when_redis_is_down(monkeypatch, caplog):
    unreachable = redis.Redis(host="127.0.0.1", port=1, socket_connect_timeout=0.2)
    monkeypatch.setattr(model_cap, "_client", lambda: unreachable)
    ran = False
    with model_slot(CallOrigin.BATCH, timeout=180):
        ran = True
    assert ran
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert [r.getMessage() for r in warnings] == [
        "Model call cap unavailable; calling without a slot"
    ]


def test_the_call_goes_ahead_when_redis_fails_while_waiting(monkeypatch, server, settings):
    settings.MODEL_CALL_WAIT_SECONDS = 10
    with ExitStack() as stack:
        for _ in range(3):
            hold(stack)
        calls = []

        def pause(seconds):
            calls.append(seconds)
            monkeypatch.setattr(
                model_cap,
                "_try_acquire",
                lambda *args: (_ for _ in ()).throw(redis.ConnectionError("gone")),
            )

        ran = False
        with model_slot(CallOrigin.LIVE, timeout=180, sleep=pause):
            ran = True
    assert ran
    assert len(calls) == 1  # it waited once, then Redis went away and the call went ahead


def test_a_slot_that_cannot_be_released_is_left_to_expire(monkeypatch, server, caplog):
    with model_slot(CallOrigin.LIVE, timeout=180):

        def broken(*args, **kwargs):
            raise redis.ConnectionError("gone")

        monkeypatch.setattr(server, "pipeline", broken)
    assert any(r.getMessage() == "Model slot not released; it will expire" for r in caplog.records)
