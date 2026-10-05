import uuid

import pytest
from django.core.management import call_command
from django.db import IntegrityError, transaction

from modules.accounts.models import User
from modules.analysis.models import AnalysisAttempt, AnalysisRun
from modules.audit.models import AuditEvent
from modules.guidelines.models import ActiveGuideline, GuidelineActivation, GuidelineVersion
from modules.reviews.models import ReviewEvent
from modules.submissions.models import ImageBlob, Submission

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin():
    return User.objects.create_user(
        email="root@example.com", username="root", password="pw-12345-xyz", role="admin"
    )


@pytest.fixture
def guideline(admin):
    return GuidelineVersion.objects.create(
        sequence=1, markdown="# G", content_hash="h" * 64, contract_version="1", created_by=admin
    )


@pytest.fixture
def run(admin, guideline):
    blob = ImageBlob.objects.create(
        sha256="a" * 64,
        original_key="orig/1",
        mime_type="image/jpeg",
        size_bytes=10,
        width=1,
        height=1,
    )
    sub = Submission.objects.create(
        source="live", image_blob=blob, original_filename="p.jpg", uploaded_by=admin
    )
    return AnalysisRun.objects.create(submission=sub, guideline_version=guideline)


def test_guideline_version_is_immutable_and_undeletable(guideline):
    guideline.markdown = "changed"
    with pytest.raises(ValueError):
        guideline.save()
    with pytest.raises(ValueError):
        guideline.delete()


def test_guideline_sequence_is_unique(admin, guideline):
    with pytest.raises(IntegrityError), transaction.atomic():
        GuidelineVersion.objects.create(
            sequence=1, markdown="x", content_hash="g" * 64, contract_version="1", created_by=admin
        )


def test_only_one_active_guideline_pointer(guideline):
    ActiveGuideline.objects.create(guideline_version=guideline)
    with pytest.raises(IntegrityError), transaction.atomic():
        ActiveGuideline.objects.create(id=2, guideline_version=guideline)


def test_activation_event_is_append_only(admin, guideline):
    event = GuidelineActivation.objects.create(
        guideline_version=guideline, actor=admin, action=GuidelineActivation.Action.ACTIVATE
    )
    event.reason = "edit"
    with pytest.raises(ValueError):
        event.save()


def test_new_run_is_queued_with_no_verdict(run):
    assert isinstance(run.pk, uuid.UUID)
    assert run.status == AnalysisRun.Status.QUEUED
    assert run.computed_verdict is None and run.effective_verdict is None
    assert run.version == 1


def test_submission_primary_run_can_be_set(run):
    sub = run.submission
    sub.primary_analysis_run = run
    sub.save()
    sub.refresh_from_db()
    assert sub.primary_analysis_run_id == run.pk


def test_attempt_numbers_are_unique_per_run(run):
    AnalysisAttempt.objects.create(analysis_run=run, attempt_number=1)
    with pytest.raises(IntegrityError), transaction.atomic():
        AnalysisAttempt.objects.create(analysis_run=run, attempt_number=1)


def test_review_event_is_append_only(admin, run):
    event = ReviewEvent.objects.create(
        analysis_run=run,
        actor=admin,
        username_snapshot="root",
        role_snapshot="admin",
        previous_verdict="needs_review",
        new_verdict="aligned",
        comment="looks fine",
        expected_version=1,
    )
    event.comment = "edited"
    with pytest.raises(ValueError):
        event.save()
    with pytest.raises(ValueError):
        event.delete()


def test_audit_event_is_append_only(admin):
    event = AuditEvent.objects.create(actor=admin, action="user.created", target_type="user")
    event.action = "other"
    with pytest.raises(ValueError):
        event.save()


def test_migrations_are_idempotent_and_complete(capsys):
    call_command("migrate", verbosity=0)
    call_command("migrate", verbosity=0)
    call_command("makemigrations", check=True, dry_run=True, verbosity=0)
