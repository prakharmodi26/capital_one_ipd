"""The scheduling process tops up the bulk queue fairly between users (ADR 0012).

Batch runs wait as `queued` in Postgres. Each tick sends as many as the queue has room for
(the capacity setting, counting runs sent and not finished), round-robin between users,
oldest batch first within a user, then oldest photo.
"""

import logging
import threading
from datetime import timedelta

import psycopg
import pytest
from django.conf import settings as django_settings
from django.utils import timezone

from modules.analysis import health, scheduling
from modules.analysis.models import AnalysisRun, ModelHealth
from tests.batch_helpers import collect_sends, make_batch, make_user, set_status

pytestmark = pytest.mark.django_db


@pytest.fixture
def sends():
    sent, patcher = collect_sends()
    yield sent
    patcher.stop()


@pytest.fixture
def capacity(settings):
    settings.ANALYSIS_BATCH_QUEUE_CAPACITY = 6
    return settings


def labels(runs_by_label):
    """run id -> label, to read a send log as 'A1 B1 A2 ...'."""
    return {str(run.pk): label for label, run in runs_by_label.items()}


def named(batch_runs, prefix):
    return {f"{prefix}{i + 1}": run for i, run in enumerate(batch_runs)}


def send_log(sends, names):
    return [names[run_id] for run_id, _ in sends]


def fresh(run):
    return AnalysisRun.objects.get(pk=run.pk)


def mark_sent(run, seconds_ago):
    AnalysisRun.objects.filter(pk=run.pk).update(
        sent_to_queue_at=timezone.now() - timedelta(seconds=seconds_ago)
    )


# ---------- capacity ----------


def test_starting_a_batch_sends_nothing_and_a_tick_sends_up_to_the_capacity(sends, capacity):
    capacity.ANALYSIS_BATCH_QUEUE_CAPACITY = 3
    _, runs = make_batch(make_user("a"), photos=5)
    assert sends == []  # the runs wait in Postgres
    assert scheduling.send_due_runs() == 3
    assert [q for _, q in sends] == ["bulk"] * 3
    assert sorted(r for r, _ in sends) == sorted(str(r.pk) for r in runs[:3])  # oldest first
    assert all(fresh(r).sent_to_queue_at for r in runs[:3])
    assert all(fresh(r).sent_to_queue_at is None for r in runs[3:])
    assert scheduling.send_due_runs() == 0  # the queue is full
    assert len(sends) == 3


def test_a_finished_run_frees_a_slot_for_the_next_photo(sends, capacity):
    capacity.ANALYSIS_BATCH_QUEUE_CAPACITY = 3
    _, runs = make_batch(make_user("a"), photos=5)
    scheduling.send_due_runs()
    set_status(runs[0], "succeeded")
    assert scheduling.send_due_runs() == 1
    assert sends[-1][0] == str(runs[3].pk)
    set_status(runs[1], "failed")
    set_status(runs[2], "cancelled")
    assert scheduling.send_due_runs() == 1  # only one photo is left to send
    assert sends[-1][0] == str(runs[4].pk)
    assert scheduling.send_due_runs() == 0


def test_running_runs_hold_a_slot_like_sent_ones(sends, capacity):
    capacity.ANALYSIS_BATCH_QUEUE_CAPACITY = 3
    _, runs = make_batch(make_user("a"), photos=6)
    set_status(runs[0], "processing", sent_to_queue_at=timezone.now())
    set_status(runs[1], "processing")  # claimed even though its sent mark is gone
    assert scheduling._in_flight_batch_runs() == 2
    assert scheduling.send_due_runs() == 1
    assert scheduling._in_flight_batch_runs() == 3
    assert scheduling.send_due_runs() == 0


def test_only_batch_runs_count_against_the_capacity(sends, capacity):
    """A live photo, and a batch photo retried by hand (live queue), never use a bulk slot."""
    capacity.ANALYSIS_BATCH_QUEUE_CAPACITY = 2
    from tests.analysis_helpers import make_run

    live = make_run("live")
    set_status(live, "processing", sent_to_queue_at=timezone.now())
    _, runs = make_batch(make_user("a"), photos=3)
    set_status(runs[0], "processing", sent_to_queue_at=timezone.now(), live_retry=True)
    assert scheduling._in_flight_batch_runs() == 0
    assert scheduling.send_due_runs() == 2
    assert {q for _, q in sends} == {"bulk"}


def test_a_batch_photo_retried_by_hand_goes_to_the_live_queue_at_once(sends, capacity):
    capacity.ANALYSIS_BATCH_QUEUE_CAPACITY = 0 + 1
    _, runs = make_batch(make_user("a"), photos=2)
    set_status(runs[0], "queued", sent_to_queue_at=timezone.now())  # fills the one bulk slot
    AnalysisRun.objects.filter(pk=runs[1].pk).update(live_retry=True)
    assert scheduling.send_due_runs() == 1
    assert sends == [(str(runs[1].pk), "live")]


def test_retry_failures_puts_photos_back_in_the_rotation_not_on_the_live_queue(
    sends, capacity, client
):
    from modules.analysis import services as analysis_services

    _, runs = make_batch(make_user("a"), photos=2)
    set_status(runs[0], "failed", live_retry=True)
    analysis_services.requeue_failed_runs(AnalysisRun.objects.filter(pk=runs[0].pk))
    scheduling.send_due_runs()
    assert (str(runs[0].pk), "bulk") in sends


# ---------- fair order ----------


def test_users_share_the_queue_round_robin_and_the_older_batch_goes_first(sends, capacity):
    capacity.ANALYSIS_BATCH_QUEUE_CAPACITY = 100
    a, b = make_user("a"), make_user("b")
    _, a_runs = make_batch(a, photos=4, started_ago=60)
    _, b_runs = make_batch(b, photos=2, started_ago=30)
    names = labels({**named(a_runs, "A"), **named(b_runs, "B")})
    scheduling.send_due_runs()
    assert send_log(sends, names) == ["A1", "B1", "A2", "B2", "A3", "A4"]


def test_three_users_each_get_one_before_anyone_gets_a_second(sends, capacity):
    capacity.ANALYSIS_BATCH_QUEUE_CAPACITY = 100
    users = [make_user(name) for name in "abc"]
    runs = {}
    for age, (name, user) in enumerate(zip("ABC", users, strict=True)):
        runs.update(named(make_batch(user, photos=3, started_ago=90 - age)[1], name))
    scheduling.send_due_runs()
    assert send_log(sends, labels(runs)) == [
        "A1", "B1", "C1", "A2", "B2", "C2", "A3", "B3", "C3"
    ]  # fmt: skip


def test_within_a_user_the_oldest_batch_goes_first_then_the_oldest_photo(sends, capacity):
    capacity.ANALYSIS_BATCH_QUEUE_CAPACITY = 100
    user = make_user("a")
    _, newer = make_batch(user, photos=2, started_ago=10, name="newer")
    _, older = make_batch(user, photos=2, started_ago=50, name="older")
    names = labels({**named(older, "old"), **named(newer, "new")})
    scheduling.send_due_runs()
    assert send_log(sends, names) == ["old1", "old2", "new1", "new2"]


def test_the_user_whose_most_recent_send_is_oldest_goes_first(sends, capacity):
    capacity.ANALYSIS_BATCH_QUEUE_CAPACITY = 3
    a, b = make_user("a"), make_user("b")
    _, a_runs = make_batch(a, photos=4, started_ago=60)
    _, b_runs = make_batch(b, photos=4, started_ago=30)
    # Both users have one photo in flight; A's was sent longer ago than B's.
    set_status(a_runs[0], "processing", sent_to_queue_at=timezone.now() - timedelta(seconds=60))
    set_status(b_runs[0], "processing", sent_to_queue_at=timezone.now() - timedelta(seconds=10))
    names = labels({**named(a_runs, "A"), **named(b_runs, "B")})
    scheduling.send_due_runs()
    assert send_log(sends, names) == ["A2"]  # one slot left: A has waited longer
    # Same slots, but now B's send is the older one.
    AnalysisRun.objects.filter(pk=a_runs[1].pk).update(status="queued", sent_to_queue_at=None)
    mark_sent(a_runs[0], 5)
    mark_sent(b_runs[0], 90)
    sends.clear()
    scheduling.send_due_runs()
    assert send_log(sends, names) == ["B2"]


def test_a_user_who_never_had_a_send_goes_before_one_who_just_had_one(sends, capacity):
    capacity.ANALYSIS_BATCH_QUEUE_CAPACITY = 3
    a, b = make_user("a"), make_user("b")
    _, a_runs = make_batch(a, photos=5, started_ago=300)  # the big batch started long ago
    _, b_runs = make_batch(b, photos=2, started_ago=5)  # a small one started just now
    set_status(a_runs[0], "processing", sent_to_queue_at=timezone.now() - timedelta(seconds=1))
    set_status(a_runs[1], "processing", sent_to_queue_at=timezone.now() - timedelta(seconds=1))
    names = labels({**named(a_runs, "A"), **named(b_runs, "B")})
    scheduling.send_due_runs()
    assert send_log(sends, names) == ["B1"]  # not stuck behind A's whole batch


@pytest.mark.parametrize(
    ("sent_ago", "first"),
    [
        (scheduling.LAST_SEND_WINDOW_SECONDS - 60, "B1"),  # A's send still counts
        (scheduling.LAST_SEND_WINDOW_SECONDS + 60, "A2"),  # it does not: A's batch is older
    ],
)
def test_a_send_older_than_the_window_counts_as_no_send(sends, capacity, sent_ago, first):
    capacity.ANALYSIS_BATCH_QUEUE_CAPACITY = 1
    a, b = make_user("a"), make_user("b")
    _, a_runs = make_batch(a, photos=2, started_ago=3 * 60 * 60)
    _, b_runs = make_batch(b, photos=1, started_ago=60)  # B never had a send
    set_status(a_runs[0], "succeeded")
    mark_sent(a_runs[0], sent_ago)
    names = labels({**named(a_runs, "A"), **named(b_runs, "B")})
    scheduling.send_due_runs()
    assert send_log(sends, names) == [first]


@pytest.mark.django_db(transaction=True)
def test_a_later_small_batch_interleaves_with_a_big_one_already_running(sends, capacity):
    """Real ticks, one transaction each: B's photos slip in as slots free up, then alternate."""
    capacity.ANALYSIS_BATCH_QUEUE_CAPACITY = 3
    a, b = make_user("a"), make_user("b")
    _, a_runs = make_batch(a, photos=8, started_ago=60)
    names = labels(named(a_runs, "A"))
    scheduling.send_due_runs()
    assert send_log(sends, names) == ["A1", "A2", "A3"]
    _, b_runs = make_batch(b, photos=3, started_ago=0)
    names.update(labels(named(b_runs, "B")))
    order = []
    claimed = {r.pk for r in a_runs[:3]}
    for _ in range(6):  # a slot frees, the scheduler ticks
        done = next(
            r for r in a_runs + b_runs if r.pk in claimed and fresh(r).status != "succeeded"
        )
        set_status(done, "succeeded")
        sends.clear()
        scheduling.send_due_runs()
        (sent,) = sends
        claimed.add(next(r.pk for r in a_runs + b_runs if str(r.pk) == sent[0]))
        order.append(names[sent[0]])
    assert order == ["B1", "A4", "B2", "A5", "B3", "A6"]


def test_every_batch_send_is_logged_with_its_batch_and_owner(sends, capacity, caplog):
    capacity.ANALYSIS_BATCH_QUEUE_CAPACITY = 100
    a, b = make_user("a"), make_user("b")
    a_batch, a_runs = make_batch(a, photos=1, started_ago=60)
    b_batch, b_runs = make_batch(b, photos=1, started_ago=30)
    with caplog.at_level(logging.INFO, logger="modules.analysis.scheduling"):
        scheduling.send_due_runs()
    sent = [r for r in caplog.records if r.getMessage() == "Batch run sent"]
    assert [(r.run_id, r.batch_id, r.owner_id) for r in sent] == [
        (str(a_runs[0].pk), str(a_batch.pk), str(a.pk)),
        (str(b_runs[0].pk), str(b_batch.pk), str(b.pk)),
    ]


# ---------- waits, pauses, resends ----------


def test_retry_waits_are_honoured_for_batch_runs(sends, capacity):
    _, runs = make_batch(make_user("a"), photos=3)
    AnalysisRun.objects.filter(pk=runs[0].pk).update(retry_at=timezone.now() + timedelta(60))
    AnalysisRun.objects.filter(pk=runs[1].pk).update(retry_at=timezone.now() - timedelta(1))
    assert scheduling.send_due_runs() == 2
    assert sorted(r for r, _ in sends) == sorted([str(runs[1].pk), str(runs[2].pk)])
    assert fresh(runs[0]).sent_to_queue_at is None


def test_batch_photos_wait_while_the_model_is_down_and_live_photos_still_go(sends, capacity):
    from tests.analysis_helpers import make_run

    live = make_run("live")
    _, runs = make_batch(make_user("a"), photos=2)
    ModelHealth.objects.update_or_create(pk=1, defaults={"is_down": True})
    assert scheduling.send_due_runs() == 1
    assert sends == [(str(live.pk), "live")]
    assert all(fresh(r).sent_to_queue_at is None and fresh(r).try_number == 0 for r in runs)
    health.mark_up()  # the probe got an answer
    assert scheduling.send_due_runs() == 2
    assert {q for _, q in sends[1:]} == {"bulk"}


def test_a_paused_photo_gives_its_slot_back_without_burning_a_try(sends, capacity):
    """The worker that finds the model down puts the run back unsent (ADR 0012)."""
    from modules.analysis import pipeline
    from tests.analysis_helpers import FakeModel

    capacity.ANALYSIS_BATCH_QUEUE_CAPACITY = 1
    _, runs = make_batch(make_user("a"), photos=2)
    scheduling.send_due_runs()
    ModelHealth.objects.update_or_create(pk=1, defaults={"is_down": True})
    model = FakeModel()
    assert pipeline.process(sends[0][0], model) == "paused"
    assert model.calls == [] and fresh(runs[0]).try_number == 0
    assert scheduling._in_flight_batch_runs() == 0
    assert scheduling.send_due_runs() == 0  # paused while down
    health.mark_up()
    assert scheduling.send_due_runs() == 1


def test_a_run_sent_but_never_claimed_is_sent_again_and_keeps_its_slot(sends, capacity):
    capacity.ANALYSIS_BATCH_QUEUE_CAPACITY = 2
    capacity.ANALYSIS_UNCLAIMED_RESEND_SECONDS = 300
    _, runs = make_batch(make_user("a"), photos=4)
    scheduling.send_due_runs()
    sends.clear()
    mark_sent(runs[0], 400)  # the message was lost
    assert scheduling.send_due_runs() == 1
    assert sends == [(str(runs[0].pk), "bulk")]  # the same run, not a third photo
    assert fresh(runs[2]).sent_to_queue_at is None
    assert scheduling.send_due_runs() == 0


def test_cancelled_and_unfinished_neighbours_are_never_sent(sends, capacity):
    _, runs = make_batch(make_user("a"), photos=3)
    set_status(runs[0], "cancelled")
    set_status(runs[1], "succeeded")
    assert scheduling.send_due_runs() == 1
    assert sends == [(str(runs[2].pk), "bulk")]


def test_a_batch_source_run_without_a_batch_row_still_goes_out(sends, capacity):
    from tests.analysis_helpers import make_run

    run = make_run("batch")
    assert scheduling.send_due_runs() == 1
    assert sends == [(str(run.pk), "bulk")]


def test_run_tick_reports_what_it_sent(sends, capacity):
    make_batch(make_user("a"), photos=2)
    report = scheduling.run_tick()
    assert report["sent"] == 2 and report["model_down"] is False


# ---------- two schedulers ----------


def test_a_second_scheduler_skips_the_top_up_while_another_one_holds_the_lock(sends, capacity):
    make_batch(make_user("a"), photos=2)
    db = django_settings.DATABASES["default"]
    other = psycopg.connect(
        dbname=db["NAME"],
        user=db["USER"],
        password=db["PASSWORD"],
        host=db["HOST"],
        port=db["PORT"],
        autocommit=True,
    )
    try:
        other.execute("SELECT pg_advisory_lock(%s)", [scheduling.TOP_UP_LOCK_KEY])
        assert scheduling.top_up_batch_queue() == 0
        assert sends == []
    finally:
        other.close()  # closing the session releases the lock
    assert scheduling.top_up_batch_queue() == 2


@pytest.mark.django_db(transaction=True)
def test_two_schedulers_ticking_together_never_send_a_run_twice_or_pass_the_capacity(
    sends, capacity
):
    from django.db import connection

    capacity.ANALYSIS_BATCH_QUEUE_CAPACITY = 5
    make_batch(make_user("a"), photos=8)
    barrier = threading.Barrier(2)

    def tick():
        try:
            barrier.wait()
            scheduling.send_due_runs()
        finally:
            connection.close()

    threads = [threading.Thread(target=tick) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    run_ids = [r for r, _ in sends]
    assert len(run_ids) == len(set(run_ids)) == 5
