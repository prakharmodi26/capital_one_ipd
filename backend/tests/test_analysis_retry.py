"""The Retry button on one failed photo (service level; the endpoint is tested with the API)."""

import threading

import pytest
from django.db import close_old_connections
from django.http import Http404
from rest_framework.exceptions import PermissionDenied

from modules.accounts.models import User
from modules.analysis import pipeline, scheduling
from modules.analysis.models import AnalysisAttempt, AnalysisRun
from modules.analysis.services import retry_run
from modules.analysis.tasks import run_analysis
from modules.audit.models import AuditEvent
from modules.submissions.models import Submission
from shared.api.exceptions import Conflict
from shared.vision import ModelUnavailable
from tests.analysis_helpers import FakeModel, make_run

pytestmark = pytest.mark.django_db


def failed_run(source=Submission.Source.LIVE, **kwargs):
    run = make_run(source, **kwargs)
    model = FakeModel()
    model.card.append(ModelUnavailable("http", 400))  # not retried by itself: fails at once
    assert pipeline.process(run.pk, model) == "failed"
    return AnalysisRun.objects.get(pk=run.pk)


def other_user():
    return User.objects.create_user("other@example.com", "other", "pw-12345-xyz", role="user")


def admin_user():
    return User.objects.create_user("boss@example.com", "boss", "pw-12345-xyz", role="admin")


def test_the_uploader_can_retry_a_failed_run(django_capture_on_commit_callbacks):
    run = failed_run()
    uploader = run.submission.uploaded_by
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        retried = retry_run(run.pk, actor=uploader)
    assert retried.status == "queued" and retried.try_number == 0 and retried.error_code == ""
    assert retried.retry_at is None and retried.sent_to_queue_at is None
    assert retried.started_at is None and retried.finished_at is None
    assert retried.claim_token is None and retried.partial_results is None
    assert len(callbacks) == 1  # one queue message after commit


def test_an_admin_can_retry_someone_elses_photo():
    run = failed_run()
    assert retry_run(run.pk, actor=admin_user()).status == "queued"


def test_another_user_cannot_retry_and_nothing_changes():
    run = failed_run()
    with pytest.raises(PermissionDenied):
        retry_run(run.pk, actor=other_user())
    run.refresh_from_db()
    assert run.status == "failed" and run.error_code == "internal_error"
    assert not AuditEvent.objects.exists()


@pytest.mark.parametrize("status", ["queued", "processing", "succeeded", "cancelled"])
def test_only_a_failed_run_can_be_retried(status):
    run = make_run()
    AnalysisRun.objects.filter(pk=run.pk).update(status=status)
    with pytest.raises(Conflict) as raised:
        retry_run(run.pk, actor=run.submission.uploaded_by)
    assert raised.value.error_code == "RUN_NOT_FAILED"
    assert AnalysisRun.objects.get(pk=run.pk).status == status


def test_an_unknown_run_is_not_found():
    with pytest.raises(Http404):
        retry_run("00000000-0000-4000-8000-000000000000", actor=admin_user())


def test_a_second_press_gets_a_conflict():
    run = failed_run()
    retry_run(run.pk, actor=run.submission.uploaded_by)
    with pytest.raises(Conflict) as raised:
        retry_run(run.pk, actor=run.submission.uploaded_by)
    assert raised.value.error_code == "RUN_NOT_FAILED"


@pytest.mark.django_db(transaction=True)
def test_simultaneous_presses_queue_the_run_once():
    run = failed_run()
    barrier = threading.Barrier(2, timeout=10)
    outcomes = []

    def press():
        close_old_connections()
        try:
            barrier.wait()
            outcomes.append(retry_run(run.pk, actor=run.submission.uploaded_by).status)
        except Conflict:
            outcomes.append("conflict")
        finally:
            close_old_connections()

    threads = [threading.Thread(target=press) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(outcomes) == ["conflict", "queued"]
    assert AuditEvent.objects.filter(action="analysis.retry").count() == 1


def test_a_retry_keeps_the_pinned_guideline_and_the_context_and_the_old_attempts():
    run = failed_run(context="Is it bright?")
    pinned = run.guideline_version_id
    retry_run(run.pk, actor=run.submission.uploaded_by)
    again = AnalysisRun.objects.get(pk=run.pk)
    assert again.guideline_version_id == pinned and again.context == "Is it bright?"
    # The failure stays on record; the next try adds to it.
    assert [(a.attempt_number, a.outcome) for a in again.attempts.all()] == [(1, "failed")]
    assert pipeline.process(run.pk, FakeModel()) == "succeeded"
    assert [(a.attempt_number, a.outcome) for a in again.attempts.all()] == [
        (1, "failed"),
        (2, "succeeded"),
    ]
    again.refresh_from_db()
    assert again.try_number == 1  # a fresh round of tries
    assert again.submission.primary_analysis_run_id == again.pk


def test_a_retry_gets_a_full_new_round_of_tries(settings):
    settings.ANALYSIS_RETRY_JITTER_SECONDS = 0
    run = make_run()
    model = FakeModel()
    for _ in range(6):
        model.card.append(ModelUnavailable("timeout"))
        model.summary.append(ModelUnavailable("timeout"))
    for _ in range(3):
        pipeline.process(run.pk, model)
        AnalysisRun.objects.filter(pk=run.pk).update(retry_at=None)
    run = AnalysisRun.objects.get(pk=run.pk)
    assert run.status == "failed" and run.try_number == 3 and run.error_code == "model_timeout"

    retry_run(run.pk, actor=run.submission.uploaded_by)
    assert pipeline.process(run.pk, model) == "queued"  # try 1 of the new round, not "out of tries"
    assert AnalysisRun.objects.get(pk=run.pk).try_number == 1


def test_a_retry_asks_the_model_again_for_both_answers():
    run = make_run()
    model = FakeModel()
    model.summary.append(ModelUnavailable("http", 400))
    assert pipeline.process(run.pk, model) == "failed"  # the card call succeeded, the summary not
    retry_run(run.pk, actor=run.submission.uploaded_by)
    assert pipeline.process(run.pk, model) == "succeeded"
    assert len(model.calls_named("full_card")) == 2  # nothing is copied from the earlier try


def test_the_retry_goes_to_the_live_queue_even_for_a_batch_photo(monkeypatch):
    sent = []
    monkeypatch.setattr(run_analysis, "apply_async", lambda args, queue: sent.append(queue))
    run = failed_run(Submission.Source.BATCH)
    retry_run(run.pk, actor=run.submission.uploaded_by)
    scheduling.send_due_runs()
    assert sent == ["live"]
    assert AnalysisRun.objects.get(pk=run.pk).live_retry is True


def test_the_retry_is_audited_with_who_and_why():
    run = failed_run()
    retry_run(run.pk, actor=run.submission.uploaded_by)
    event = AuditEvent.objects.get(action="analysis.retry")
    assert event.actor_id == run.submission.uploaded_by_id
    assert event.target_type == "analysis_run" and event.target_id == str(run.pk)
    assert event.before == {"status": "failed", "error_code": "internal_error"}
    assert event.after["status"] == "queued" and event.after["queue"] == "live"
    assert AnalysisAttempt.objects.filter(analysis_run=run).count() == 1
