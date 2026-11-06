"""`Submission.batch_id` becomes a foreign key to `Batch` without losing a value."""

import uuid

import pytest
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor

from modules.accounts.models import User
from modules.batches.models import Batch
from modules.guidelines.models import GuidelineVersion
from modules.submissions.models import ImageBlob, Submission
from tests.card_helpers import card_for

BEFORE = [
    ("submissions", "0001_initial"),
    ("analysis", "0003_analysis_pipeline"),
    ("batches", "0001_initial"),
]
AFTER = [("submissions", "0002_submission_batch_foreign_key")]


def migrate(targets):
    executor = MigrationExecutor(connection)
    executor.migrate(targets)
    return executor.loader.project_state(targets).apps


@pytest.fixture
def at_latest_after_the_test():
    yield
    migrate([("submissions", "0002_submission_batch_foreign_key")])


@pytest.mark.django_db(transaction=True)
def test_existing_batch_ids_survive_and_become_real_batches(at_latest_after_the_test):
    old = migrate(BEFORE)  # the state before the foreign key
    user = User.objects.create_user("u@example.com", "uploader", "password-12345")
    version = GuidelineVersion.objects.create(
        sequence=1,
        markdown="# G",
        content_hash="h" * 64,
        contract_version="1",
        answer_card=card_for("# G"),
        created_by=user,
    )
    blob = ImageBlob.objects.create(
        sha256="c" * 64, original_key="k", mime_type="image/png", size_bytes=1, width=1, height=1
    )
    OldBatch = old.get_model("batches", "Batch")
    OldSubmission = old.get_model("submissions", "Submission")
    OldRun = old.get_model("analysis", "AnalysisRun")
    known, started_orphan, draft_orphan = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    OldBatch.objects.create(pk=known, name="Known", created_by_id=user.pk)

    def photo(batch_id, name):
        return OldSubmission.objects.create(
            source="batch" if batch_id else "live",
            batch_id=batch_id,
            image_blob_id=blob.pk,
            original_filename=name,
            uploaded_by_id=user.pk,
        )

    in_known = photo(known, "known.png")
    in_started = photo(started_orphan, "started-1.png")
    photo(started_orphan, "started-2.png")
    in_draft = photo(draft_orphan, "draft.png")
    live = photo(None, "live.png")
    OldRun.objects.create(submission_id=in_started.pk, guideline_version_id=version.pk)

    migrate(AFTER)

    assert Submission.objects.count() == 5  # nothing was lost
    assert Submission.objects.get(pk=in_known.pk).batch_id == known
    assert Submission.objects.get(pk=in_started.pk).batch_id == started_orphan
    assert Submission.objects.get(pk=in_draft.pk).batch_id == draft_orphan
    assert Submission.objects.get(pk=live.pk).batch_id is None
    assert Batch.objects.count() == 3
    assert Batch.objects.get(pk=known).name == "Known"  # an existing batch is left alone
    started = Batch.objects.get(pk=started_orphan)  # one that had a run keeps its guideline
    assert started.name == "Imported batch" and started.created_by_id == user.pk
    assert started.started_at is not None and started.guideline_version_id == version.pk
    draft = Batch.objects.get(pk=draft_orphan)
    assert draft.started_at is None and draft.guideline_version_id is None
    # the column is a real foreign key now
    with pytest.raises(IntegrityError), transaction.atomic():
        Submission.objects.filter(pk=live.pk).update(batch_id=uuid.uuid4())
        connection.check_constraints()
