"""`Submission.batch_id` becomes a foreign key to `Batch` without losing a value."""

import uuid

import pytest
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor

from modules.accounts.models import User
from modules.batches.models import Batch
from modules.submissions.models import ImageBlob, Submission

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
    migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())  # every app, not just one


@pytest.mark.django_db(transaction=True)
def test_existing_batch_ids_survive_and_become_a_foreign_key(at_latest_after_the_test):
    old = migrate(BEFORE)  # the state before the foreign key
    user = User.objects.create_user("u@example.com", "uploader", "password-12345")
    blob = ImageBlob.objects.create(
        sha256="c" * 64, original_key="k", mime_type="image/png", size_bytes=1, width=1, height=1
    )
    OldBatch = old.get_model("batches", "Batch")
    OldSubmission = old.get_model("submissions", "Submission")
    known = uuid.uuid4()
    OldBatch.objects.create(pk=known, name="Known", created_by_id=user.pk)

    def photo(batch_id, name):
        return OldSubmission.objects.create(
            source="batch" if batch_id else "live",
            batch_id=batch_id,
            image_blob_id=blob.pk,
            original_filename=name,
            uploaded_by_id=user.pk,
        )

    first = photo(known, "known-1.png")
    second = photo(known, "known-2.png")
    live = photo(None, "live.png")

    migrate(AFTER)

    assert Submission.objects.count() == 3  # nothing was lost
    assert Submission.objects.get(pk=first.pk).batch_id == known
    assert Submission.objects.get(pk=second.pk).batch_id == known
    assert Submission.objects.get(pk=live.pk).batch_id is None
    assert list(Batch.objects.values_list("pk", "name")) == [(known, "Known")]
    # the column is a real foreign key now
    with pytest.raises(IntegrityError), transaction.atomic():
        Submission.objects.filter(pk=live.pk).update(batch_id=uuid.uuid4())
        connection.check_constraints()
