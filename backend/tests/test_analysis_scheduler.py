"""The scheduling process: sending due runs, resends, crash recovery and the model-down pause."""

import threading
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from django.core.management import call_command
from django.db import close_old_connections
from django.utils import timezone
from kombu.exceptions import OperationalError

from modules.analysis import health, pipeline, scheduling
from modules.analysis.models import AnalysisAttempt, AnalysisRun, ModelHealth
from modules.analysis.tasks import run_analysis
from tests.analysis_helpers import FakeModel, make_run

pytestmark = pytest.mark.django_db


@pytest.fixture
def sends():
    """Collect what the scheduler puts on the queues instead of using Redis."""
    sent = []

    def apply_async(args, queue):
        sent.append((args[0], queue))

    with patch.object(run_analysis, "apply_async", side_effect=apply_async):
        yield sent


def fresh(run):
    return AnalysisRun.objects.get(pk=run.pk)


def ago(seconds):
    return timezone.now() - timedelta(seconds=seconds)


# ---------- sending ----------


def test_a_new_run_the_api_could_not_send_goes_to_the_live_queue(sends):
    run = make_run("live")
    assert scheduling.send_due_runs() == 1
    assert sends == [(str(run.pk), "live")]
    assert fresh(run).sent_to_queue_at is not None
    assert scheduling.send_due_runs() == 0  # sent runs are not sent again


def test_batch_source_runs_go_to_the_bulk_queue_for_now(sends):
    run = make_run("batch")
    scheduling.send_due_runs()
    assert sends == [(str(run.pk), "bulk")]


def test_a_run_retried_by_hand_goes_to_the_live_queue_even_for_a_batch_photo(sends):
    run = make_run("batch")
    AnalysisRun.objects.filter(pk=run.pk).update(live_retry=True)
    scheduling.send_due_runs()
    assert sends == [(str(run.pk), "live")]


def test_due_retries_go_out_on_time_and_not_before(sends):
    live, batch = make_run("live"), make_run("batch")
    for run in (live, batch):
        AnalysisRun.objects.filter(pk=run.pk).update(
            retry_at=timezone.now() + timedelta(seconds=60)
        )
    assert scheduling.send_due_runs() == 0
    for run in (live, batch):
        AnalysisRun.objects.filter(pk=run.pk).update(retry_at=ago(1))
    assert scheduling.send_due_runs() == 2
    assert sorted(sends) == sorted([(str(live.pk), "live"), (str(batch.pk), "bulk")])


def test_a_run_sent_but_never_claimed_is_sent_again_after_the_timeout(sends, settings):
    settings.ANALYSIS_UNCLAIMED_RESEND_SECONDS = 300
    run = make_run("live")
    AnalysisRun.objects.filter(pk=run.pk).update(sent_to_queue_at=ago(100))
    assert scheduling.send_due_runs() == 0  # recently sent: give the workers time
    AnalysisRun.objects.filter(pk=run.pk).update(sent_to_queue_at=ago(301))
    assert scheduling.send_due_runs() == 1
    assert sends == [(str(run.pk), "live")]
    assert fresh(run).sent_to_queue_at > ago(5)


def test_only_queued_runs_are_sent(sends):
    for status in ("processing", "succeeded", "failed", "cancelled"):
        run = make_run("live")
        AnalysisRun.objects.filter(pk=run.pk).update(status=status)
    assert scheduling.send_due_runs() == 0 and sends == []


def test_live_runs_are_sent_before_an_older_bulk_backlog(sends):
    old_batch = make_run("batch")
    newer_live = make_run("live")
    scheduling.send_due_runs(limit=1)
    assert sends == [(str(newer_live.pk), "live")]
    assert fresh(old_batch).sent_to_queue_at is None


def test_a_broker_outage_leaves_runs_unsent_for_the_next_tick(sends):
    first, second = make_run("live"), make_run("live")
    with patch.object(run_analysis, "apply_async", side_effect=OperationalError("refused")):
        assert scheduling.send_due_runs() == 0
    assert fresh(first).sent_to_queue_at is None and fresh(second).sent_to_queue_at is None
    assert scheduling.send_due_runs() == 2


@pytest.mark.django_db(transaction=True)
def test_two_schedulers_never_send_the_same_run_twice():
    runs = [make_run("live") for _ in range(8)]
    sent, lock = [], threading.Lock()
    barrier = threading.Barrier(2, timeout=10)

    def apply_async(args, queue):
        with lock:
            sent.append(args[0])

    def tick():
        close_old_connections()
        try:
            barrier.wait()
            scheduling.send_due_runs()
        finally:
            close_old_connections()

    with patch.object(run_analysis, "apply_async", side_effect=apply_async):
        threads = [threading.Thread(target=tick) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    assert sorted(sent) == sorted(str(r.pk) for r in runs)  # each exactly once


def test_scheduling_takes_its_time_from_postgres_not_from_this_process(sends, monkeypatch):
    run = make_run("live")
    AnalysisRun.objects.filter(pk=run.pk).update(retry_at=ago(1))
    monkeypatch.setattr(timezone, "now", lambda: datetime(2000, 1, 1, tzinfo=UTC))
    assert scheduling.send_due_runs() == 1  # due by the database clock, whatever Python thinks


# ---------- recovering crashed workers ----------


def test_a_run_whose_claim_expired_gets_an_abandoned_try_and_is_queued_again(sends):
    run = make_run("live")
    pipeline.claim_run(run.pk)
    AnalysisRun.objects.filter(pk=run.pk).update(claim_expires_at=ago(1))

    assert scheduling.recover_expired_claims() == {"requeued": 1, "failed": 0, "cancelled": 0}
    run = fresh(run)
    assert run.status == "queued" and run.claim_token is None and run.claim_expires_at is None
    assert run.sent_to_queue_at is None and run.try_number == 1
    (attempt,) = AnalysisAttempt.objects.filter(analysis_run=run)
    assert attempt.outcome == "abandoned" and attempt.error_code == "abandoned"
    assert attempt.finished_at is not None

    scheduling.send_due_runs()  # and the same tick sends it again
    assert sends == [(str(run.pk), "live")]


def test_a_claim_that_has_not_expired_is_left_alone():
    run = make_run("live")
    pipeline.claim_run(run.pk)
    assert scheduling.recover_expired_claims() == {"requeued": 0, "failed": 0, "cancelled": 0}
    assert fresh(run).status == "processing"


def test_a_photo_that_crashes_the_worker_every_time_fails_as_abandoned_after_three_tries():
    run = make_run("live")
    for expected_try in (1, 2, 3):
        claim = pipeline.claim_run(run.pk)
        assert claim.try_number == expected_try
        AnalysisRun.objects.filter(pk=run.pk).update(claim_expires_at=ago(1))  # the worker died
        scheduling.recover_expired_claims()
    run = fresh(run)
    assert run.status == "failed" and run.error_code == "abandoned"
    assert run.finished_at is not None and run.claim_token is None
    assert [a.outcome for a in AnalysisAttempt.objects.filter(analysis_run=run)] == [
        "abandoned"
    ] * 3
    assert pipeline.claim_run(run.pk) is None  # failed runs are not claimed


def test_recovery_then_a_new_worker_finishes_the_run(sends):
    run, model = make_run("live"), FakeModel()
    pipeline.claim_run(run.pk)
    AnalysisRun.objects.filter(pk=run.pk).update(claim_expires_at=ago(1))
    scheduling.recover_expired_claims()
    assert pipeline.process(run.pk, model) == "succeeded"
    assert [a.outcome for a in AnalysisAttempt.objects.filter(analysis_run=run)] == [
        "abandoned",
        "succeeded",
    ]


# ---------- the model-down pause ----------


def take_model_down(settings):
    for _ in range(settings.MODEL_DOWN_FAILURE_THRESHOLD):
        health.record_try(answered=False, outage_failed=True)
    assert health.is_down()


def test_batch_photos_are_not_sent_while_the_model_is_down_but_live_ones_are(sends, settings):
    live, batch = make_run("live"), make_run("batch")
    take_model_down(settings)
    assert scheduling.send_due_runs() == 1
    assert sends == [(str(live.pk), "live")]
    assert fresh(batch).sent_to_queue_at is None and fresh(batch).try_number == 0

    health.mark_up()
    scheduling.send_due_runs()
    assert (str(batch.pk), "bulk") in sends


def test_batch_resends_also_pause_while_the_model_is_down(sends, settings):
    batch = make_run("batch")
    AnalysisRun.objects.filter(pk=batch.pk).update(sent_to_queue_at=ago(10_000))
    take_model_down(settings)
    assert scheduling.send_due_runs() == 0


def test_the_scheduler_probes_the_model_every_interval_and_resumes_when_it_answers(sends, settings):
    settings.MODEL_PROBE_INTERVAL_SECONDS = 10
    batch = make_run("batch")
    take_model_down(settings)
    probes = []

    def down():
        probes.append(1)
        return False

    assert scheduling.probe_model(down) is None  # the 10 s have not passed since it went down
    ModelHealth.objects.filter(pk=1).update(last_probe_at=ago(11))
    assert scheduling.probe_model(down) == "down"
    assert scheduling.probe_model(down) is None  # one probe per interval
    assert len(probes) == 1 and health.is_down()

    ModelHealth.objects.filter(pk=1).update(last_probe_at=ago(11))
    assert scheduling.probe_model(lambda: True) == "up"
    assert not health.is_down()
    assert ModelHealth.objects.get().consecutive_failures == 0
    scheduling.send_due_runs()
    assert sends == [(str(batch.pk), "bulk")]


def test_no_probe_is_made_while_the_model_is_up():
    assert scheduling.probe_model(lambda: pytest.fail("probed a healthy model")) is None


def test_batch_runs_wait_without_burning_tries_through_a_whole_outage(sends, settings):
    batch = make_run("batch")
    take_model_down(settings)
    for _ in range(3):
        scheduling.run_tick()
        assert pipeline.process(batch.pk, FakeModel()) == "paused"
    assert fresh(batch).try_number == 0
    assert AnalysisAttempt.objects.filter(analysis_run=batch).count() == 0


# ---------- the loop ----------


def test_run_tick_reports_what_it_did(sends):
    run = make_run("live")
    held = make_run("live")
    pipeline.claim_run(held.pk)
    AnalysisRun.objects.filter(pk=held.pk).update(claim_expires_at=ago(1))
    report = scheduling.run_tick()
    assert report == {
        "recovered": {"requeued": 1, "failed": 0, "cancelled": 0},
        "probe": None,
        "sent": 2,  # the new run and the recovered one
        "model_down": False,
    }
    assert sorted(sends) == sorted([(str(run.pk), "live"), (str(held.pk), "live")])


def test_the_command_runs_one_tick_with_once(sends):
    run = make_run("live")
    call_command("run_scheduler", "--once")
    assert sends == [(str(run.pk), "live")]


def test_a_failing_tick_is_logged_and_does_not_stop_the_command(caplog):
    with patch.object(scheduling, "run_tick", side_effect=RuntimeError("db blip")):
        call_command("run_scheduler", "--once")
    assert "Scheduler tick failed" in caplog.text
