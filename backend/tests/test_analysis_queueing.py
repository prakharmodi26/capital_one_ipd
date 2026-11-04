from unittest.mock import patch

import pytest
from django.db import transaction

from modules.accounts.models import User
from modules.analysis.models import AnalysisRun
from modules.analysis.services import enqueue_run, queue_for
from modules.analysis.tasks import run_analysis
from modules.guidelines.models import GuidelineVersion
from modules.submissions.models import ImageBlob, Submission

pytestmark = pytest.mark.django_db


@pytest.fixture
def make_run():
    user = User.objects.create_user(
        email="u@example.com", username="u", password="pw-12345-xyz", role="user"
    )
    guideline = GuidelineVersion.objects.create(
        sequence=1, markdown="# G", content_hash="h" * 64, contract_version="1", created_by=user
    )
    blob = ImageBlob.objects.create(
        sha256="a" * 64,
        original_key="orig/1",
        mime_type="image/jpeg",
        size_bytes=10,
        width=1,
        height=1,
    )

    def _make(source):
        sub = Submission.objects.create(
            source=source, image_blob=blob, original_filename="p.jpg", uploaded_by=user
        )
        return AnalysisRun.objects.create(submission=sub, guideline_version=guideline)

    return _make


@pytest.mark.parametrize(("source", "queue"), [("live", "live"), ("batch", "bulk")])
def test_runs_route_to_queue_by_submission_source(make_run, source, queue):
    assert queue_for(make_run(source)) == queue


def test_enqueue_waits_for_commit_and_sends_only_the_run_id(
    make_run, django_capture_on_commit_callbacks
):
    run = make_run("live")
    with patch.object(run_analysis, "apply_async") as send:
        with django_capture_on_commit_callbacks(execute=False) as callbacks:
            enqueue_run(run)
        send.assert_not_called()
        assert len(callbacks) == 1
        callbacks[0]()
    send.assert_called_once_with(args=[str(run.pk)], queue="live")


def test_rolled_back_enqueue_sends_nothing(make_run):
    run = make_run("batch")
    with patch.object(run_analysis, "apply_async") as send:
        with pytest.raises(RuntimeError), transaction.atomic():
            enqueue_run(run)
            raise RuntimeError
    send.assert_not_called()


def test_task_reads_durable_state_and_skips_runs_that_are_not_queued(make_run):
    run = make_run("live")
    assert run_analysis(str(run.pk)) == "queued"
    AnalysisRun.objects.filter(pk=run.pk).update(status=AnalysisRun.Status.CANCELLED)
    assert run_analysis(str(run.pk)) == "cancelled"


def _age(run, seconds):
    from datetime import timedelta

    from django.utils import timezone

    AnalysisRun.objects.filter(pk=run.pk).update(
        created_at=timezone.now() - timedelta(seconds=seconds)
    )


def test_reconcile_requeues_only_stale_queued_runs_on_their_own_queue(
    make_run, settings, django_capture_on_commit_callbacks
):
    from modules.analysis.services import requeue_stale_runs

    settings.ANALYSIS_RECONCILE_AFTER_SECONDS = 60
    stale_live, stale_bulk = make_run("live"), make_run("batch")
    fresh, done = make_run("live"), make_run("live")
    for r in (stale_live, stale_bulk, done):
        _age(r, 120)
    AnalysisRun.objects.filter(pk=done.pk).update(status=AnalysisRun.Status.SUCCEEDED)

    with (
        patch.object(run_analysis, "apply_async") as send,
        django_capture_on_commit_callbacks(execute=True),
    ):
        assert requeue_stale_runs() == 2
    sent = {(c.kwargs["args"][0], c.kwargs["queue"]) for c in send.call_args_list}
    assert sent == {(str(stale_live.pk), "live"), (str(stale_bulk.pk), "bulk")}
    assert str(fresh.pk) not in {s[0] for s in sent}


def test_a_broker_outage_does_not_fail_the_request(make_run, django_capture_on_commit_callbacks):
    from kombu.exceptions import OperationalError

    run = make_run(Submission.Source.LIVE)
    with patch.object(run_analysis, "apply_async", side_effect=OperationalError("refused")):
        with django_capture_on_commit_callbacks(execute=True):
            enqueue_run(run)  # must not raise
    run.refresh_from_db()
    assert run.status == AnalysisRun.Status.QUEUED  # the sweep resends it later
