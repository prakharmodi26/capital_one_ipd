"""Queue routing and sending. The scheduler's own behavior is in test_analysis_scheduler.py."""

from unittest.mock import patch

import pytest
from django.db import transaction

from modules.analysis import pipeline
from modules.analysis.models import AnalysisRun
from modules.analysis.services import enqueue_run, is_batch_run, queue_for
from modules.analysis.tasks import run_analysis
from modules.submissions.models import Submission
from tests.analysis_helpers import FakeModel, make_run
from tests.card_helpers import adapter_factory

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(("source", "queue"), [("live", "live"), ("batch", "bulk")])
def test_runs_route_to_queue_by_submission_source(source, queue):
    assert queue_for(make_run(source)) == queue


def test_the_retry_button_sends_even_a_batch_photo_to_the_live_queue():
    run = make_run("batch")
    assert is_batch_run(run)
    run.live_retry = True
    assert queue_for(run) == "live" and not is_batch_run(run)


def test_enqueue_waits_for_commit_and_sends_only_the_run_id(django_capture_on_commit_callbacks):
    run = make_run("live")
    with patch.object(run_analysis, "apply_async") as send:
        with django_capture_on_commit_callbacks(execute=False) as callbacks:
            enqueue_run(run)
        send.assert_not_called()
        assert len(callbacks) == 1
        callbacks[0]()
    send.assert_called_once_with(args=[str(run.pk)], queue="live")


def test_a_sent_run_is_marked_as_sent_to_the_queue(django_capture_on_commit_callbacks):
    run = make_run("live")
    assert run.sent_to_queue_at is None
    with (
        patch.object(run_analysis, "apply_async"),
        django_capture_on_commit_callbacks(execute=True),
    ):
        enqueue_run(run)
    run.refresh_from_db()
    assert run.sent_to_queue_at is not None


def test_rolled_back_enqueue_sends_nothing():
    run = make_run("batch")
    with patch.object(run_analysis, "apply_async") as send:
        with pytest.raises(RuntimeError), transaction.atomic():
            enqueue_run(run)
            raise RuntimeError
    send.assert_not_called()


def test_the_task_only_hands_the_run_id_to_the_pipeline():
    run = make_run("live")
    with patch.object(pipeline, "process", return_value="succeeded") as process:
        assert run_analysis(str(run.pk)) == "succeeded"
    process.assert_called_once_with(str(run.pk))


def test_the_task_skips_runs_that_are_not_queued(monkeypatch):
    run = make_run("live")
    model = FakeModel()
    monkeypatch.setattr(pipeline, "QwenAdapter", adapter_factory(model))
    AnalysisRun.objects.filter(pk=run.pk).update(status=AnalysisRun.Status.CANCELLED)
    assert run_analysis(str(run.pk)) == "cancelled"
    assert model.calls == []


def test_a_broker_outage_does_not_fail_the_request(django_capture_on_commit_callbacks):
    from kombu.exceptions import OperationalError

    run = make_run(Submission.Source.LIVE)
    with patch.object(run_analysis, "apply_async", side_effect=OperationalError("refused")):
        with django_capture_on_commit_callbacks(execute=True):
            enqueue_run(run)  # must not raise
    run.refresh_from_db()
    assert run.status == AnalysisRun.Status.QUEUED  # the scheduler sends it on its next tick
    assert run.sent_to_queue_at is None
