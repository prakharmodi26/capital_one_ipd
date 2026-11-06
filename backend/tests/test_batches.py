"""The batch endpoints on real data (ADR 0014): create, upload, start, progress, cancel, retry.

The queue side (fair sending, capacity, the model-down pause) is in test_batch_scheduling.py,
and the upload limits are in test_upload_rate_limits.py.
"""

import uuid
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone

from modules.analysis import health, pipeline
from modules.analysis.models import AnalysisRun, ModelHealth
from modules.analysis.tasks import run_analysis
from modules.audit.models import AuditEvent
from modules.batches import contract
from modules.batches.models import Batch, RejectedBatchItem
from modules.guidelines.models import ActiveGuideline
from modules.submissions import derivatives
from modules.submissions.models import ImageBlob, Submission
from shared.storage import StorageUnavailable
from tests.analysis_helpers import FakeModel
from tests.batch_helpers import (
    API,
    client_for,
    ensure_guideline,
    make_batch,
    make_user,
    photo,
    png,
    set_status,
    shared_blob,
)
from tests.test_uploads import bad_checksum_png

pytestmark = pytest.mark.django_db
JSON = "application/json"


@pytest.fixture
def owner():
    return make_user("owner")


@pytest.fixture
def mine(owner):
    return client_for(owner)


@pytest.fixture
def other():
    return client_for(make_user("other"))


@pytest.fixture
def admin():
    return client_for(make_user("boss", admin=True))


@pytest.fixture
def guideline():
    return ensure_guideline()


def error_code(response):
    return response.json()["error"]["code"]


def create(client, **body):
    return client.post(f"{API}/batches", body, content_type=JSON)


def get(client, batch_id):
    return client.get(f"{API}/batches/{batch_id}").json()["data"]


def act(client, batch_id, action, **body):
    return client.post(f"{API}/batches/{batch_id}/{action}", body or None, content_type=JSON)


def fresh(run):
    return AnalysisRun.objects.get(pk=run.pk)


# --- create and read ------------------------------------------------------------


def test_create_makes_an_empty_draft_owned_by_the_caller(mine):
    response = create(mine, name="Spring")
    assert response.status_code == 201
    batch = response.json()["data"]
    assert batch["name"] == "Spring" and batch["status"] == "draft"
    assert batch["created_by"]["username"] == "owner"
    assert batch["context"] is None and batch["started_at"] is None and batch["finished_at"] is None
    assert batch["guideline_version_id"] is None and batch["guideline_sequence"] is None
    assert batch["waiting_for_model"] is False
    assert batch["progress"] == {
        "total": 0,
        "accepted": 0,
        "rejected": 0,
        "queued": 0,
        "processing": 0,
        "succeeded": 0,
        "failed": 0,
        "cancelled": 0,
    }
    assert Batch.objects.get(pk=batch["id"]).started_at is None


def test_create_without_a_name_gets_a_dated_one(mine):
    batch = create(mine).json()["data"]
    assert batch["name"].startswith("Batch ") and batch["name"].endswith(" UTC")


def test_create_rejects_a_long_name(mine):
    assert create(mine, name="x" * 121).status_code == 400
    assert create(mine, name="x" * 120).status_code == 201


def test_the_list_is_newest_first_and_paginated(mine, owner):
    batches = [make_batch(owner, photos=1, started=False, name=f"b{i}")[0] for i in range(3)]
    now = timezone.now()
    for age, batch in enumerate(batches):  # b0 is the oldest
        Batch.objects.filter(pk=batch.pk).update(created_at=now - timedelta(hours=3 - age))
    body = mine.get(f"{API}/batches?page_size=2").json()
    assert [b["name"] for b in body["data"]] == ["b2", "b1"]
    assert body["pagination"] == {"page": 1, "page_size": 2, "total_items": 3, "total_pages": 2}
    second = mine.get(f"{API}/batches?page_size=2&page=2").json()
    assert [b["name"] for b in second["data"]] == ["b0"]


def test_the_list_filters_by_creator_and_status(mine, owner):
    teammate = make_user("teammate")
    make_batch(owner, photos=1, started=False, name="mine-draft")
    make_batch(owner, photos=1, name="mine-queued")
    done, runs = make_batch(teammate, photos=1, name="theirs-done")
    set_status(runs[0], "succeeded")

    def names(query):
        return sorted(b["name"] for b in mine.get(f"{API}/batches?{query}").json()["data"])

    assert names(f"created_by={teammate.pk}") == ["theirs-done"]
    assert names(f"created_by={owner.pk}") == ["mine-draft", "mine-queued"]
    assert names("status=draft") == ["mine-draft"]
    assert names("status=queued") == ["mine-queued"]
    assert names("status=completed") == ["theirs-done"]
    assert names(f"status=queued&created_by={teammate.pk}") == []
    assert mine.get(f"{API}/batches?status=bogus").status_code == 400
    assert mine.get(f"{API}/batches?created_by=not-a-uuid").status_code == 400


def test_everyone_can_see_every_batch(other, owner):
    batch, _ = make_batch(owner, photos=1)
    seen = get(other, batch.pk)
    assert seen["created_by"]["username"] == "owner"
    assert other.get(f"{API}/batches/{uuid.uuid4()}").status_code == 404
    assert other.get(f"{API}/batches/{uuid.uuid4()}/photos").status_code == 404


# --- progress and status, derived from the runs ---------------------------------


def test_progress_counts_every_photo_by_its_run_and_add_up(mine, owner):
    batch, runs = make_batch(owner, photos=7)
    set_status(runs[0], "succeeded")
    set_status(runs[1], "succeeded")
    set_status(runs[2], "failed")
    set_status(runs[3], "processing")
    set_status(runs[4], "cancelled")
    # runs[5] waits to retry, runs[6] is plainly queued: both count as queued
    AnalysisRun.objects.filter(pk=runs[5].pk).update(retry_at=timezone.now() + timedelta(60))
    RejectedBatchItem.objects.create(
        batch=batch,
        filename="notes.pdf",
        size_bytes=10,
        rejection_code="unsupported_type",
        rejection_message=contract.REJECTIONS["unsupported_type"],
        uploaded_by=owner,
    )
    data = get(mine, batch.pk)
    assert data["progress"] == {
        "total": 8,
        "accepted": 7,
        "rejected": 1,
        "queued": 2,
        "processing": 1,
        "succeeded": 2,
        "failed": 1,
        "cancelled": 1,
    }
    assert data["status"] == "processing" and data["finished_at"] is None
    assert data["guideline_version_id"] and data["guideline_sequence"] == 1


def test_a_photo_counts_by_its_latest_run_only(mine, owner):
    batch, runs = make_batch(owner, photos=1)
    set_status(runs[0], "failed")
    newer = AnalysisRun.objects.create(
        submission=runs[0].submission, guideline_version=runs[0].guideline_version
    )
    set_status(newer, "succeeded")
    progress = get(mine, batch.pk)["progress"]
    assert (progress["succeeded"], progress["failed"], progress["accepted"]) == (1, 0, 1)
    # a retry of failures leaves the superseded failed run alone
    assert act(mine, batch.pk, "retry-failures").status_code == 409


def test_the_status_follows_the_photos(mine, owner):
    draft, _ = make_batch(owner, photos=2, started=False)
    assert get(mine, draft.pk)["status"] == "draft"

    batch, runs = make_batch(owner, photos=2)
    assert get(mine, batch.pk)["status"] == "queued"  # started, nothing tried yet

    set_status(runs[0], "processing")
    assert get(mine, batch.pk)["status"] == "processing"
    set_status(runs[0], "succeeded")  # one done, one still waiting, nothing running
    assert get(mine, batch.pk)["status"] == "processing"

    set_status(runs[1], "failed")
    done = get(mine, batch.pk)
    assert done["status"] == "completed"
    assert done["finished_at"] is not None
    assert done["finished_at"] == max(
        r.finished_at for r in AnalysisRun.objects.filter(submission__batch=batch)
    ).isoformat().replace("+00:00", "Z")


def test_a_retry_waiting_photo_keeps_the_batch_open(mine, owner):
    batch, runs = make_batch(owner, photos=1)
    set_status(runs[0], "processing")
    AnalysisRun.objects.filter(pk=runs[0].pk).update(
        status="queued", retry_at=timezone.now() + timedelta(seconds=30)
    )
    data = get(mine, batch.pk)
    assert data["status"] == "processing" and data["progress"]["queued"] == 1


def test_waiting_for_model_shows_while_the_model_is_down_and_photos_wait(mine, owner):
    batch, runs = make_batch(owner, photos=2)
    assert get(mine, batch.pk)["waiting_for_model"] is False
    ModelHealth.objects.update_or_create(pk=1, defaults={"is_down": True})
    assert health.is_down()
    assert get(mine, batch.pk)["waiting_for_model"] is True
    set_status(runs[0], "succeeded")
    set_status(runs[1], "succeeded")  # nothing waits any more
    assert get(mine, batch.pk)["waiting_for_model"] is False
    draft, _ = make_batch(owner, photos=1, started=False)
    assert get(mine, draft.pk)["waiting_for_model"] is False


# --- photos ----------------------------------------------------------------------


def test_photos_list_every_record_in_upload_order_with_rejections_and_status(mine, owner):
    batch, runs = make_batch(owner, photos=2)
    set_status(runs[0], "succeeded")
    set_status(runs[1], "failed", error_code="model_output_too_long")
    teammate = make_user("teammate")
    submissions = list(Submission.objects.filter(batch=batch).order_by("created_at"))
    # a rejected file that arrived between the two photos, sent by a teammate
    rejected = RejectedBatchItem.objects.create(
        batch=batch,
        filename="notes.pdf",
        size_bytes=2048,
        rejection_code="unsupported_type",
        rejection_message=contract.REJECTIONS["unsupported_type"],
        uploaded_by=teammate,
        created_at=submissions[0].created_at + timedelta(microseconds=1),
    )
    photos = mine.get(f"{API}/batches/{batch.pk}/photos").json()["data"]
    assert [p["filename"] for p in photos] == [
        submissions[0].original_filename,
        "notes.pdf",
        submissions[1].original_filename,
    ]
    first, rejected_row, last = photos
    assert first["state"] == "accepted" and first["status"] == "succeeded"
    assert first["run_id"] == str(runs[0].pk) and first["submission_id"] == str(submissions[0].pk)
    assert first["uploaded_by"]["username"] == "owner" and first["size_bytes"] == 1234
    assert first["error_code"] is None and first["can_retry"] is None
    assert rejected_row["state"] == "rejected" and rejected_row["id"] == str(rejected.pk)
    assert rejected_row["rejection_code"] == "unsupported_type"
    assert rejected_row["rejection_message"] == contract.REJECTIONS["unsupported_type"]
    assert rejected_row["submission_id"] is None and rejected_row["run_id"] is None
    assert rejected_row["status"] is None and rejected_row["uploaded_by"]["username"] == "teammate"
    assert last["status"] == "failed" and last["error_code"] == "model_output_too_long"
    assert last["error_message"] and last["can_retry"] is False


def test_photos_are_paginated_across_both_kinds(mine, owner):
    batch, _ = make_batch(owner, photos=3, started=False)
    RejectedBatchItem.objects.create(
        batch=batch,
        filename="x.gif",
        size_bytes=1,
        rejection_code="unsupported_type",
        rejection_message="m",
        uploaded_by=owner,
    )
    page_1 = mine.get(f"{API}/batches/{batch.pk}/photos?page_size=2").json()
    page_2 = mine.get(f"{API}/batches/{batch.pk}/photos?page_size=2&page=2").json()
    assert page_1["pagination"]["total_items"] == 4 and page_1["pagination"]["total_pages"] == 2
    assert len(page_1["data"]) == 2 and len(page_2["data"]) == 2
    assert len({p["id"] for p in page_1["data"] + page_2["data"]}) == 4


def test_a_draft_photo_has_no_run_yet(mine, owner):
    batch, _ = make_batch(owner, photos=1, started=False)
    (row,) = mine.get(f"{API}/batches/{batch.pk}/photos").json()["data"]
    assert row["state"] == "accepted" and row["run_id"] is None and row["status"] is None


# --- upload ----------------------------------------------------------------------


def test_upload_stores_a_real_photo_with_its_thumbnail(mine, owner):
    batch = create(mine).json()["data"]
    response = mine.post(f"{API}/batches/{batch['id']}/uploads", photo())
    assert response.status_code == 201
    data = response.json()["data"]
    assert data["state"] == "accepted" and data["filename"] == "a.png"
    assert data["run_id"] is None and data["status"] is None and data["rejection_code"] is None
    assert data["uploaded_by"]["username"] == "owner"
    submission = Submission.objects.get(pk=data["submission_id"])
    assert submission.source == Submission.Source.BATCH and str(submission.batch_id) == batch["id"]
    assert not AnalysisRun.objects.filter(submission=submission).exists()
    blob = ImageBlob.objects.get(pk=submission.image_blob_id)
    assert derivatives.thumbnail_name() in blob.derived_keys
    assert derivatives.model_copy_name() in blob.derived_keys
    assert get(mine, batch["id"])["progress"]["accepted"] == 1


def test_an_admin_may_upload_into_another_users_batch_and_is_recorded_as_uploader(admin, owner):
    batch, _ = make_batch(owner, photos=0, started=False)
    data = admin.post(f"{API}/batches/{batch.pk}/uploads", photo()).json()["data"]
    assert data["uploaded_by"]["username"] == "boss"


@pytest.mark.parametrize(
    ("make_file", "code"),
    [
        (lambda: photo("notes.txt", b"hello", "text/plain"), "unsupported_type"),
        (lambda: photo("renamed.jpg", png(), "image/jpeg"), "unsupported_type"),
        (lambda: photo("noextension", png(), "image/png"), "unsupported_type"),
        (lambda: photo("broken.png", b"not really a png"), "unreadable"),
        (lambda: photo("bad_crc.png", bad_checksum_png()), "unreadable"),
        (lambda: photo("big.png", b"0" * (20 * 1024 * 1024 + 1)), "too_large"),
    ],
)
def test_a_bad_file_is_recorded_as_rejected_with_a_reason_and_no_image(
    mine, owner, make_file, code
):
    batch, _ = make_batch(owner, photos=0, started=False)
    blobs_before = ImageBlob.objects.count()
    response = mine.post(f"{API}/batches/{batch.pk}/uploads", make_file())
    assert response.status_code == 201  # a rejected file is a record, not an error
    data = response.json()["data"]
    assert data["state"] == "rejected" and data["rejection_code"] == code
    assert data["rejection_message"] == contract.REJECTIONS[code]
    assert data["submission_id"] is None and data["run_id"] is None
    item = RejectedBatchItem.objects.get(pk=data["id"])
    assert item.batch_id == batch.pk and item.uploaded_by == owner and item.rejection_code == code
    assert not Submission.objects.filter(batch=batch).exists()
    assert ImageBlob.objects.count() == blobs_before  # nothing was stored
    progress = get(mine, batch.pk)["progress"]
    assert (progress["total"], progress["accepted"], progress["rejected"]) == (1, 0, 1)
    # the rejection survives a refresh
    (row,) = mine.get(f"{API}/batches/{batch.pk}/photos").json()["data"]
    assert row["state"] == "rejected" and row["rejection_code"] == code


def test_a_photo_over_the_pixel_limit_is_rejected_as_too_many_pixels(mine, owner, monkeypatch):
    batch, _ = make_batch(owner, photos=0, started=False)
    monkeypatch.setattr("shared.images.MAX_IMAGE_PIXELS", 10)
    data = mine.post(f"{API}/batches/{batch.pk}/uploads", photo()).json()["data"]
    assert data["state"] == "rejected" and data["rejection_code"] == "too_many_pixels"
    assert "40 megapixels" in data["rejection_message"]


def test_a_photo_the_image_prep_cannot_read_is_rejected_as_unreadable(mine, owner):
    batch, _ = make_batch(owner, photos=0, started=False)
    from shared import image_prep

    with patch.object(image_prep, "prepare", side_effect=image_prep.ImageRejected("bad")):
        data = mine.post(f"{API}/batches/{batch.pk}/uploads", photo()).json()["data"]
    assert data["state"] == "rejected" and data["rejection_code"] == "unreadable"
    assert not Submission.objects.filter(batch=batch).exists()


def test_a_rejected_filename_is_kept_without_its_path(mine, owner):
    batch, _ = make_batch(owner, photos=0, started=False)
    upload = photo("../../etc/notes.txt", b"hello", "text/plain")
    data = mine.post(f"{API}/batches/{batch.pk}/uploads", upload).json()["data"]
    assert data["filename"] == "notes.txt"


def test_upload_needs_a_file(mine, owner):
    batch, _ = make_batch(owner, photos=0, started=False)
    assert mine.post(f"{API}/batches/{batch.pk}/uploads", {}).status_code == 400


def test_storage_being_down_is_an_error_not_a_rejection(mine, owner):
    batch, _ = make_batch(owner, photos=0, started=False)
    with patch("modules.submissions.services.get_storage") as storage:
        storage.return_value.put.side_effect = StorageUnavailable
        response = mine.post(f"{API}/batches/{batch.pk}/uploads", photo())
    assert response.status_code == 503 and error_code(response) == "STORAGE_UNAVAILABLE"
    assert not RejectedBatchItem.objects.filter(batch=batch).exists()
    assert not Submission.objects.filter(batch=batch).exists()


# --- membership lock and the cap ---------------------------------------------------


def test_the_real_cap_takes_the_1000th_photo_and_refuses_the_1001st(mine, owner):
    batch, _ = make_batch(owner, photos=0, started=False)
    blob = shared_blob()
    Submission.objects.bulk_create(
        Submission(
            source=Submission.Source.BATCH,
            batch=batch,
            image_blob=blob,
            original_filename=f"{i}.png",
            uploaded_by=owner,
        )
        for i in range(998)
    )
    RejectedBatchItem.objects.create(
        batch=batch,
        filename="x.gif",
        size_bytes=1,
        rejection_code="unsupported_type",
        rejection_message="m",
        uploaded_by=owner,
    )  # 999 records, one of them rejected
    assert mine.post(f"{API}/batches/{batch.pk}/uploads", photo()).status_code == 201
    full = mine.post(f"{API}/batches/{batch.pk}/uploads", photo())
    assert full.status_code == 409 and error_code(full) == "BATCH_FULL"
    assert get(mine, batch.pk)["progress"]["total"] == 1000


def test_the_same_photo_twice_makes_two_independent_submissions_and_runs(mine, owner, guideline):
    batch = create(mine).json()["data"]
    first = mine.post(f"{API}/batches/{batch['id']}/uploads", photo()).json()["data"]
    second = mine.post(f"{API}/batches/{batch['id']}/uploads", photo()).json()["data"]
    assert first["submission_id"] != second["submission_id"]
    blobs = Submission.objects.filter(batch_id=batch["id"]).values_list("image_blob", flat=True)
    assert len(set(blobs)) == 1  # the bytes are stored once
    act(mine, batch["id"], "start")
    assert AnalysisRun.objects.filter(submission__batch_id=batch["id"]).count() == 2


def test_a_batch_refuses_more_than_the_cap_counting_rejected_files(mine, owner, settings):
    settings.BATCH_MAX_PHOTOS = 3
    batch, _ = make_batch(owner, photos=0, started=False)
    assert mine.post(f"{API}/batches/{batch.pk}/uploads", photo()).status_code == 201
    assert mine.post(f"{API}/batches/{batch.pk}/uploads", photo("a.txt", b"x", "text/plain"))
    assert mine.post(f"{API}/batches/{batch.pk}/uploads", photo()).status_code == 201
    full = mine.post(f"{API}/batches/{batch.pk}/uploads", photo())
    assert full.status_code == 409 and error_code(full) == "BATCH_FULL"
    rejected_too = mine.post(
        f"{API}/batches/{batch.pk}/uploads", photo("b.txt", b"x", "text/plain")
    )
    assert rejected_too.status_code == 409 and error_code(rejected_too) == "BATCH_FULL"
    assert get(mine, batch.pk)["progress"]["total"] == 3


def test_a_started_batch_takes_no_more_photos(mine, owner, guideline):
    batch, _ = make_batch(owner, photos=2)
    response = mine.post(f"{API}/batches/{batch.pk}/uploads", photo())
    assert response.status_code == 409 and error_code(response) == "BATCH_NOT_DRAFT"
    assert Submission.objects.filter(batch=batch).count() == 2
    response = mine.post(f"{API}/batches/{batch.pk}/uploads", photo("x.txt", b"x", "text/plain"))
    assert response.status_code == 409 and error_code(response) == "BATCH_NOT_DRAFT"
    assert not RejectedBatchItem.objects.filter(batch=batch).exists()


@pytest.mark.django_db(transaction=True)
def test_concurrent_uploads_cannot_pass_the_cap_or_the_lock(owner, settings):
    """Two requests at once must never both take the last place."""
    import threading

    from django.db import connection

    settings.BATCH_MAX_PHOTOS = 3
    batch, _ = make_batch(owner, photos=2, started=False)
    ready = threading.Barrier(2)
    results = []

    def upload():
        try:
            client = client_for(owner)
            ready.wait()
            results.append(client.post(f"{API}/batches/{batch.pk}/uploads", photo()).status_code)
        finally:
            connection.close()

    threads = [threading.Thread(target=upload) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == [201, 409]
    assert Submission.objects.filter(batch=batch).count() == 3


# --- start ---------------------------------------------------------------------------


def test_start_pins_the_guideline_and_queues_a_run_for_every_accepted_photo(mine, owner, guideline):
    batch, _ = make_batch(owner, photos=3, started=False)
    RejectedBatchItem.objects.create(
        batch=batch,
        filename="x.gif",
        size_bytes=1,
        rejection_code="unsupported_type",
        rejection_message="m",
        uploaded_by=owner,
    )
    with patch.object(run_analysis, "apply_async") as apply_async:
        response = act(mine, batch.pk, "start", context="Spring campaign")
    assert response.status_code == 202
    assert not apply_async.called  # starting queues; the scheduler sends
    data = response.json()["data"]
    assert data["status"] == "queued" and data["context"] == "Spring campaign"
    assert data["started_at"] and data["guideline_version_id"] == str(guideline.pk)
    assert data["guideline_sequence"] == guideline.sequence
    assert data["progress"]["queued"] == 3 and data["progress"]["rejected"] == 1
    runs = AnalysisRun.objects.filter(submission__batch=batch)
    assert runs.count() == 3
    for run in runs:
        assert run.status == "queued" and run.context == "Spring campaign"
        assert run.guideline_version_id == guideline.pk and run.sent_to_queue_at is None
        assert run.try_number == 0 and run.live_retry is False
    stored = Batch.objects.get(pk=batch.pk)
    assert stored.started_at and stored.guideline_version_id == guideline.pk and stored.version == 2
    assert AuditEvent.objects.filter(action="batch.start", target_id=str(batch.pk)).exists()


def test_start_without_context_stores_none(mine, owner, guideline):
    batch, _ = make_batch(owner, photos=1, started=False)
    data = act(mine, batch.pk, "start").json()["data"]
    assert data["context"] is None
    assert AnalysisRun.objects.get(submission__batch=batch).context == ""


def test_a_later_guideline_change_does_not_touch_a_started_batch(mine, owner, guideline):
    batch, _ = make_batch(owner, photos=1, started=False)
    act(mine, batch.pk, "start")
    newer = ensure_guideline(markdown="# New\n- Different.")
    assert ActiveGuideline.objects.get(pk=1).guideline_version_id == newer.pk
    data = get(mine, batch.pk)
    assert data["guideline_version_id"] == str(guideline.pk)
    assert AnalysisRun.objects.get(submission__batch=batch).guideline_version_id == guideline.pk


def test_start_is_refused_without_any_accepted_photo(mine, owner, guideline):
    empty, _ = make_batch(owner, photos=0, started=False)
    response = act(mine, empty.pk, "start")
    assert response.status_code == 409 and error_code(response) == "BATCH_EMPTY"
    only_rejected, _ = make_batch(owner, photos=0, started=False)
    RejectedBatchItem.objects.create(
        batch=only_rejected,
        filename="x.gif",
        size_bytes=1,
        rejection_code="unsupported_type",
        rejection_message="m",
        uploaded_by=owner,
    )
    response = act(mine, only_rejected.pk, "start")
    assert response.status_code == 409 and error_code(response) == "BATCH_EMPTY"
    assert get(mine, only_rejected.pk)["status"] == "draft"


def test_start_is_refused_for_a_started_batch(mine, owner, guideline):
    batch, _ = make_batch(owner, photos=1)
    response = act(mine, batch.pk, "start")
    assert response.status_code == 409 and error_code(response) == "BATCH_NOT_DRAFT"


def test_start_is_refused_without_a_guideline(mine, owner):
    batch, _ = make_batch(owner, photos=1, started=False)
    ActiveGuideline.objects.all().delete()
    response = act(mine, batch.pk, "start")
    assert response.status_code == 409 and error_code(response) == "NO_ACTIVE_GUIDELINE"


def test_start_is_refused_when_the_active_guideline_has_no_answer_card(mine, owner):
    batch, _ = make_batch(owner, photos=1, started=False)
    ensure_guideline(card=False, markdown="# Old\n- Saved before cards.")
    response = act(mine, batch.pk, "start")
    assert response.status_code == 409 and error_code(response) == "NO_ANSWER_CARD"
    assert not AnalysisRun.objects.filter(submission__batch=batch).exists()
    assert get(mine, batch.pk)["status"] == "draft"  # nothing changed


def test_start_rejects_context_over_2000_characters(mine, owner, guideline):
    batch, _ = make_batch(owner, photos=1, started=False)
    assert act(mine, batch.pk, "start", context="x" * 2001).status_code == 400
    assert get(mine, batch.pk)["status"] == "draft"
    assert act(mine, batch.pk, "start", context="x" * 2000).status_code == 202


@pytest.mark.django_db(transaction=True)
def test_two_starts_at_once_queue_every_photo_exactly_once(owner, guideline):
    import threading

    from django.db import connection

    batch, _ = make_batch(owner, photos=3, started=False)
    ready = threading.Barrier(2)
    results = []

    def start():
        try:
            client = client_for(owner)
            ready.wait()
            results.append(act(client, batch.pk, "start").status_code)
        finally:
            connection.close()

    threads = [threading.Thread(target=start) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == [202, 409]
    assert AnalysisRun.objects.filter(submission__batch=batch).count() == 3


# --- cancel ---------------------------------------------------------------------------


def test_cancel_takes_effect_at_once_for_queued_and_retry_waiting_runs(mine, owner):
    batch, runs = make_batch(owner, photos=4)
    set_status(runs[1], "queued", sent_to_queue_at=timezone.now())  # sent, not yet claimed
    AnalysisRun.objects.filter(pk=runs[2].pk).update(retry_at=timezone.now() + timedelta(30))
    set_status(runs[3], "succeeded")
    response = act(mine, batch.pk, "cancel")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["status"] == "completed" and data["finished_at"] is not None
    assert data["progress"]["cancelled"] == 3 and data["progress"]["succeeded"] == 1
    assert data["progress"]["queued"] == 0
    for run in runs[:3]:
        run = fresh(run)
        assert run.status == "cancelled" and run.retry_at is None and run.finished_at
    assert fresh(runs[3]).status == "succeeded"  # a finished photo is left alone
    assert AuditEvent.objects.filter(action="batch.cancel", target_id=str(batch.pk)).exists()


def test_a_run_that_was_sent_but_not_claimed_is_skipped_when_a_worker_picks_it_up(mine, owner):
    batch, runs = make_batch(owner, photos=1)
    set_status(runs[0], "queued", sent_to_queue_at=timezone.now())
    act(mine, batch.pk, "cancel")
    model = FakeModel()
    assert pipeline.process(runs[0].pk, model) == "cancelled"
    assert model.calls == []  # no model call, no try
    assert fresh(runs[0]).try_number == 0


def test_running_photos_finish_after_a_cancel_and_the_batch_is_cancelling_until_then(mine, owner):
    batch, runs = make_batch(owner, photos=3)
    claim = pipeline.claim_run(runs[0].pk)
    assert claim is not None  # photo 1 is running
    data = act(mine, batch.pk, "cancel").json()["data"]
    assert data["status"] == "cancelling" and data["finished_at"] is None
    assert data["progress"]["processing"] == 1 and data["progress"]["cancelled"] == 2
    assert fresh(runs[0]).status == "processing"  # running work is never interrupted
    # it finishes normally and the batch is completed
    outcome = pipeline.run_try(AnalysisRun.objects.get(pk=runs[0].pk), FakeModel())
    assert pipeline.save_outcome(claim, outcome) == "succeeded"
    done = get(mine, batch.pk)
    assert done["status"] == "completed" and done["finished_at"] is not None
    assert done["progress"]["succeeded"] == 1 and done["progress"]["cancelled"] == 2


def test_a_running_photo_that_hits_a_transient_error_after_a_cancel_is_cancelled_not_retried(
    mine, owner
):
    from shared.vision import ModelUnavailable

    batch, runs = make_batch(owner, photos=1)
    claim = pipeline.claim_run(runs[0].pk)
    act(mine, batch.pk, "cancel")
    model = FakeModel()
    model.card.append(ModelUnavailable("connection"))
    model.summary.append(ModelUnavailable("connection"))
    outcome = pipeline.run_try(AnalysisRun.objects.get(pk=runs[0].pk), model)
    assert outcome.failure and outcome.failure.code == "model_unreachable"
    assert pipeline.save_outcome(claim, outcome) == "cancelled"
    run = fresh(runs[0])
    assert run.status == "cancelled" and run.retry_at is None and run.finished_at
    assert run.attempts.get().outcome == "failed"  # the try is on record with its code
    assert get(mine, batch.pk)["status"] == "completed"


def test_a_run_whose_worker_crashed_in_a_cancelled_batch_is_cancelled(mine, owner):
    from modules.analysis import scheduling

    batch, runs = make_batch(owner, photos=1)
    pipeline.claim_run(runs[0].pk)
    act(mine, batch.pk, "cancel")
    AnalysisRun.objects.filter(pk=runs[0].pk).update(
        claim_expires_at=timezone.now() - timedelta(seconds=1)
    )
    assert scheduling.recover_expired_claims() == {"requeued": 0, "failed": 0, "cancelled": 1}
    assert fresh(runs[0]).status == "cancelled"
    assert get(mine, batch.pk)["status"] == "completed"


def test_a_retry_saved_while_a_cancel_commits_is_cancelled_by_the_next_scheduler_pass(mine, owner):
    """The worker read the batch just before the cancel committed, so it queued a retry."""
    from modules.analysis import scheduling
    from shared.vision import ModelUnavailable

    batch, runs = make_batch(owner, photos=1)
    claim = pipeline.claim_run(runs[0].pk)
    model = FakeModel()
    model.card.append(ModelUnavailable("timeout"))
    model.summary.append(ModelUnavailable("timeout"))
    outcome = pipeline.run_try(AnalysisRun.objects.get(pk=runs[0].pk), model)
    act(mine, batch.pk, "cancel")  # the photo runs, so the cancel leaves it alone
    with patch("modules.batches.state.cancel_requested_for_run", return_value=False):
        assert pipeline.save_outcome(claim, outcome) == "queued"
    AnalysisRun.objects.filter(pk=runs[0].pk).update(retry_at=timezone.now())  # wait is over
    with patch.object(run_analysis, "apply_async") as apply_async:
        assert scheduling.send_due_runs() == 0
    assert not apply_async.called
    run = fresh(runs[0])
    assert run.status == "cancelled" and run.retry_at is None and run.finished_at
    data = get(mine, batch.pk)
    assert data["status"] == "completed" and data["progress"]["cancelled"] == 1


def test_cancel_refusals(mine, owner):
    draft, _ = make_batch(owner, photos=1, started=False)
    response = act(mine, draft.pk, "cancel")
    assert response.status_code == 409 and error_code(response) == "BATCH_NOT_STARTED"

    done, runs = make_batch(owner, photos=1)
    set_status(runs[0], "succeeded")
    response = act(mine, done.pk, "cancel")
    assert response.status_code == 409 and error_code(response) == "BATCH_NOT_CANCELLABLE"

    cancelling, runs = make_batch(owner, photos=2)
    pipeline.claim_run(runs[0].pk)
    assert act(mine, cancelling.pk, "cancel").status_code == 200
    again = act(mine, cancelling.pk, "cancel")
    assert again.status_code == 409 and error_code(again) == "BATCH_NOT_CANCELLABLE"


# --- retry failures -----------------------------------------------------------------


def test_retry_failures_queues_only_the_failed_photos_with_fresh_tries(mine, owner):
    batch, runs = make_batch(owner, photos=4)
    pinned = runs[0].guideline_version_id
    set_status(runs[0], "failed", error_code="model_output_too_long", try_number=3)
    set_status(runs[1], "failed", error_code="model_busy", try_number=3, live_retry=True)
    set_status(runs[2], "succeeded")
    set_status(runs[3], "cancelled")
    response = act(mine, batch.pk, "retry-failures")
    assert response.status_code == 202
    data = response.json()["data"]
    assert data["status"] == "processing" and data["finished_at"] is None
    assert data["progress"]["queued"] == 2 and data["progress"]["failed"] == 0
    assert data["progress"]["succeeded"] == 1 and data["progress"]["cancelled"] == 1
    for run in map(fresh, runs[:2]):  # every failed photo, whatever its can_retry
        assert run.status == "queued" and run.try_number == 0 and run.error_code == ""
        assert run.retry_at is None and run.sent_to_queue_at is None and run.finished_at is None
        assert run.claim_token is None and run.partial_results is None
        assert run.live_retry is False  # back through the fair rotation, not the live queue
        assert run.guideline_version_id == pinned
        assert run.attempts.count() == 1  # the failed try stays on record
    assert fresh(runs[2]).status == "succeeded" and fresh(runs[3]).status == "cancelled"
    assert AuditEvent.objects.filter(action="batch.retry_failures").exists()


def test_retry_failures_reopens_a_completed_batch(mine, owner):
    batch, runs = make_batch(owner, photos=2)
    set_status(runs[0], "succeeded")
    set_status(runs[1], "failed")
    assert get(mine, batch.pk)["status"] == "completed"
    reopened = act(mine, batch.pk, "retry-failures").json()["data"]
    assert reopened["status"] == "processing" and reopened["finished_at"] is None


def test_retry_failures_after_a_finished_cancel_works_and_the_cancel_no_longer_applies(mine, owner):
    batch, runs = make_batch(owner, photos=2)
    set_status(runs[0], "failed")
    act(mine, batch.pk, "cancel")  # the other photo is cancelled; the batch is completed
    assert Batch.objects.get(pk=batch.pk).cancel_requested_at is not None
    assert act(mine, batch.pk, "retry-failures").status_code == 202
    assert Batch.objects.get(pk=batch.pk).cancel_requested_at is None
    claim = pipeline.claim_run(runs[0].pk)
    assert get(mine, batch.pk)["status"] == "processing"  # not "cancelling"
    assert claim is not None


def test_retry_failures_refusals(mine, owner):
    draft, _ = make_batch(owner, photos=1, started=False)
    response = act(mine, draft.pk, "retry-failures")
    assert response.status_code == 409 and error_code(response) == "BATCH_NOT_STARTED"

    clean, runs = make_batch(owner, photos=1)
    set_status(runs[0], "succeeded")
    response = act(mine, clean.pk, "retry-failures")
    assert response.status_code == 409 and error_code(response) == "NOTHING_TO_RETRY"

    cancelling, runs = make_batch(owner, photos=3)
    set_status(runs[0], "failed")
    pipeline.claim_run(runs[1].pk)
    act(mine, cancelling.pk, "cancel")
    response = act(mine, cancelling.pk, "retry-failures")
    assert response.status_code == 409 and error_code(response) == "BATCH_CANCELLING"
    assert fresh(runs[0]).status == "failed"


# --- retrying one photo of a batch ------------------------------------------------------


def test_one_photo_of_a_cancelling_batch_cannot_be_retried_by_hand(mine, owner):
    batch, runs = make_batch(owner, photos=3)
    set_status(runs[0], "failed")
    pipeline.claim_run(runs[1].pk)
    act(mine, batch.pk, "cancel")
    response = mine.post(f"{API}/analysis-runs/{runs[0].pk}/retry")
    assert response.status_code == 409 and error_code(response) == "BATCH_CANCELLING"
    assert fresh(runs[0]).status == "failed"


def test_one_photo_retry_after_a_finished_cancel_goes_to_the_live_queue(mine, owner):
    batch, runs = make_batch(owner, photos=2)
    set_status(runs[0], "failed")
    act(mine, batch.pk, "cancel")
    response = mine.post(f"{API}/analysis-runs/{runs[0].pk}/retry")
    assert response.status_code == 202
    run = fresh(runs[0])
    assert run.status == "queued" and run.live_retry is True
    assert Batch.objects.get(pk=batch.pk).cancel_requested_at is None
    assert get(mine, batch.pk)["status"] == "processing"


# --- who may do what -------------------------------------------------------------------


@pytest.mark.parametrize("action", ["start", "cancel", "retry-failures"])
def test_only_the_creator_or_an_admin_may_change_a_batch(mine, other, admin, owner, action):
    for client, allowed in ((other, False), (mine, True), (admin, True)):
        batch, runs = make_batch(owner, photos=2, started=action != "start")
        set_status(runs[0], "failed") if runs else None
        response = act(client, batch.pk, action)
        if allowed:
            assert response.status_code in (200, 202)
        else:
            assert response.status_code == 403 and error_code(response) == "FORBIDDEN"
            assert fresh(runs[0]).status == "failed" if runs else True


def test_only_the_creator_or_an_admin_may_upload(mine, other, admin, owner):
    batch, _ = make_batch(owner, photos=0, started=False)
    refused = other.post(f"{API}/batches/{batch.pk}/uploads", photo())
    assert refused.status_code == 403 and error_code(refused) == "FORBIDDEN"
    assert not Submission.objects.filter(batch=batch).exists()
    assert mine.post(f"{API}/batches/{batch.pk}/uploads", photo()).status_code == 201
    assert admin.post(f"{API}/batches/{batch.pk}/uploads", photo()).status_code == 201


def test_a_rejected_upload_by_someone_else_is_refused_too(other, owner):
    batch, _ = make_batch(owner, photos=0, started=False)
    refused = other.post(f"{API}/batches/{batch.pk}/uploads", photo("x.txt", b"x", "text/plain"))
    assert refused.status_code == 403
    assert not RejectedBatchItem.objects.filter(batch=batch).exists()


def test_a_regular_user_can_create_and_read_but_not_change_anothers_batch(other, owner):
    batch, _ = make_batch(owner, photos=1)
    assert other.get(f"{API}/batches/{batch.pk}").status_code == 200
    assert other.get(f"{API}/batches/{batch.pk}/photos").status_code == 200
    assert create(other).status_code == 201


def test_an_unknown_batch_is_404_for_every_action(mine):
    for action in ("uploads", "start", "cancel", "retry-failures"):
        response = mine.post(f"{API}/batches/{uuid.uuid4()}/{action}")
        assert response.status_code == 404 and error_code(response) == "NOT_FOUND"


def test_an_unauthenticated_caller_gets_401(client):
    assert client.get(f"{API}/batches").status_code == 401
    assert client.post(f"{API}/batches/{uuid.uuid4()}/start").status_code == 401


# --- data rules -------------------------------------------------------------------------


def test_a_batch_that_has_started_must_pin_a_guideline(owner):
    from django.db import IntegrityError, transaction

    batch, _ = make_batch(owner, photos=0, started=False)
    with pytest.raises(IntegrityError), transaction.atomic():
        Batch.objects.filter(pk=batch.pk).update(started_at=timezone.now())
    with pytest.raises(IntegrityError), transaction.atomic():
        Batch.objects.filter(pk=batch.pk).update(cancel_requested_at=timezone.now())


def test_a_rejected_item_cannot_be_edited(owner):
    batch, _ = make_batch(owner, photos=0, started=False)
    item = RejectedBatchItem.objects.create(
        batch=batch,
        filename="x.gif",
        size_bytes=1,
        rejection_code="unsupported_type",
        rejection_message="m",
        uploaded_by=owner,
    )
    item.filename = "other"
    with pytest.raises(ValueError, match="append-only"):
        item.save()
    with pytest.raises(ValueError, match="append-only"):
        item.delete()
