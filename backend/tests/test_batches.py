"""Contract tests for the stub batch endpoints (fixed fake data, ADR 0014)."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client

from shared import stubs
from tests.test_uploads import bad_checksum_png

pytestmark = pytest.mark.django_db
API = "/api/v1"


@pytest.fixture(autouse=True)
def accounts(db):
    from modules.accounts.models import User

    User.objects.create_user("user@example.com", "demo-user", "password")
    User.objects.create_user("admin@example.com", "demo-admin", "password", role=User.Role.ADMIN)


def signed_in(email):
    client = Client()
    client.post(
        f"{API}/auth/login",
        {"email": email, "password": "password"},
        content_type="application/json",
    )
    return client


@pytest.fixture
def user():
    return signed_in("user@example.com")


@pytest.fixture
def admin():
    return signed_in("admin@example.com")


def error_code(response):
    return response.json()["error"]["code"]


def photo(name="a.png", content=stubs.PNG_BYTES, content_type="image/png"):
    return {"file": SimpleUploadedFile(name, content, content_type=content_type)}


# --- read ---------------------------------------------------------------


def test_list_is_newest_first_and_paginated(user):
    body = user.get(f"{API}/batches").json()
    created = [b["created_at"] for b in body["data"]]
    assert created == sorted(created, reverse=True)
    assert body["pagination"]["total_items"] == len(stubs.BATCHES)


def test_list_filters_by_creator_and_status(user):
    mine = user.get(f"{API}/batches?created_by={stubs.TEAMMATE_ID}").json()["data"]
    assert [b["id"] for b in mine] == [str(stubs.BATCH_COMPLETED_ID)]
    done = user.get(f"{API}/batches?status=completed").json()["data"]
    assert len(done) == 2
    drafts = user.get(f"{API}/batches?status=draft").json()["data"]
    assert {b["status"] for b in drafts} == {"draft"} and len(drafts) == 2
    assert user.get(f"{API}/batches?status=bogus").status_code == 400


def test_everyone_can_see_every_batch(user):
    other = user.get(f"{API}/batches/{stubs.BATCH_COMPLETED_ID}")  # created by a teammate
    assert other.status_code == 200
    assert other.json()["data"]["created_by"]["username"] == "teammate"
    assert user.get(f"{API}/batches/{stubs.MISSING_ID}").status_code == 404


def test_batch_progress_counts_add_up(user):
    batch = user.get(f"{API}/batches/{stubs.BATCH_PROCESSING_ID}").json()["data"]
    p = batch["progress"]
    assert batch["status"] == "processing" and batch["waiting_for_model"] is True
    assert p["total"] == 6 and p["accepted"] == 6 and p["rejected"] == 0
    assert (p["succeeded"], p["failed"], p["cancelled"]) == (3, 1, 0)
    assert p["queued"] + p["processing"] + p["succeeded"] + p["failed"] + p["cancelled"] == 6
    assert batch["guideline_version_id"] == str(stubs.GUIDELINE_ID) and batch["context"]


def test_a_draft_has_no_guideline_or_context_yet(user):
    batch = user.get(f"{API}/batches/{stubs.BATCH_DRAFT_ID}").json()["data"]
    assert batch["status"] == "draft" and batch["started_at"] is None
    assert batch["guideline_version_id"] is None and batch["context"] is None
    assert batch["progress"]["rejected"] == 1 and batch["progress"]["total"] == 3


def test_photos_show_each_status_and_the_rejection(user):
    photos = user.get(f"{API}/batches/{stubs.BATCH_COMPLETED_ID}/photos").json()["data"]
    assert [p["status"] for p in photos] == [
        "succeeded",
        "succeeded",
        "failed",
        "failed",
        "cancelled",
    ]
    failed = [p for p in photos if p["status"] == "failed"]
    assert [p["can_retry"] for p in failed] == [True, False]
    assert all(p["uploaded_by"]["username"] == "teammate" for p in photos)
    draft = user.get(f"{API}/batches/{stubs.BATCH_DRAFT_ID}/photos").json()["data"]
    rejected = next(p for p in draft if p["state"] == "rejected")
    assert rejected["rejection_code"] == "unsupported_type" and rejected["submission_id"] is None
    accepted = next(p for p in draft if p["state"] == "accepted")
    assert accepted["run_id"] is None and accepted["status"] is None
    assert user.get(f"{API}/batches/{stubs.MISSING_ID}/photos").status_code == 404


def test_a_busy_model_failure_used_every_try(user):
    busy = next(p for p in stubs.BATCH_PHOTOS[stubs.BATCH_PROCESSING_ID] if p["status"] == "failed")
    assert busy["error_code"] == "model_busy"
    status = user.get(f"{API}/analysis-runs/{busy['run_id']}/status").json()["data"]
    assert status["try_count"] == status["max_tries"] == 3
    attempts = user.get(f"{API}/analysis-runs/{busy['run_id']}/attempts").json()["data"]
    assert [a["outcome"] for a in attempts] == ["retry_scheduled", "retry_scheduled", "failed"]
    assert {a["error_code"] for a in attempts} == {"model_busy"}
    assert attempts[0]["started_at"] == status["started_at"]
    assert all(
        a["finished_at"] < b["started_at"] for a, b in zip(attempts, attempts[1:], strict=False)
    )
    assert attempts[-1]["finished_at"] == status["finished_at"]


def test_batch_times_follow_create_upload_start_and_finish(user):
    for batch in user.get(f"{API}/batches").json()["data"]:
        photos = user.get(f"{API}/batches/{batch['id']}/photos").json()["data"]
        assert all(batch["created_at"] < p["created_at"] for p in photos)
        for p in (p for p in photos if p["submission_id"]):
            submission = user.get(f"{API}/submissions/{p['submission_id']}").json()["data"]
            assert submission["created_at"] == p["created_at"]
        if not batch["started_at"]:
            continue
        assert all(p["created_at"] < batch["started_at"] for p in photos)
        runs = [
            user.get(f"{API}/analysis-runs/{p['run_id']}").json()["data"]
            for p in photos
            if p["run_id"]
        ]
        assert all(r["created_at"] >= batch["started_at"] for r in runs)
        if batch["status"] == "completed":
            assert batch["finished_at"] == max(r["finished_at"] for r in runs)


def test_batch_photos_join_history_with_the_batch_id(user):
    rows = user.get(f"{API}/history?batch_id={stubs.BATCH_PROCESSING_ID}").json()["data"]
    assert len(rows) == 6 and {r["source"] for r in rows} == {"batch"}
    run = user.get(f"{API}/analysis-runs/{rows[0]['latest_run_id']}").json()["data"]
    assert run["context"] == stubs.BATCH_CONTEXT


# --- create and upload -----------------------------------------------------


def test_create_makes_an_empty_draft_owned_by_the_caller(user):
    response = user.post(f"{API}/batches", {"name": "Spring"}, content_type="application/json")
    assert response.status_code == 201
    batch = response.json()["data"]
    assert batch["name"] == "Spring" and batch["status"] == "draft"
    assert batch["created_by"]["username"] == "demo-user"
    assert batch["progress"]["total"] == 0


def test_create_without_a_name_gets_a_generated_one(user):
    batch = user.post(f"{API}/batches", {}, content_type="application/json").json()["data"]
    assert batch["name"].startswith("Batch ")


def test_create_rejects_a_long_name(user):
    response = user.post(f"{API}/batches", {"name": "x" * 121}, content_type="application/json")
    assert response.status_code == 400


def test_upload_accepts_a_real_photo(user):
    response = user.post(f"{API}/batches/{stubs.BATCH_DRAFT_ID}/uploads", photo())
    assert response.status_code == 201
    data = response.json()["data"]
    assert data["state"] == "accepted" and data["submission_id"] and data["run_id"] is None
    assert data["filename"] == "a.png" and data["rejection_code"] is None


@pytest.mark.parametrize(
    ("upload", "code"),
    [
        (photo("notes.txt", b"hello", "text/plain"), "unsupported_type"),
        (photo("renamed.jpg", stubs.PNG_BYTES, "image/jpeg"), "unsupported_type"),
        (photo("broken.png", b"not really a png"), "unreadable"),
        (photo("bad_crc.png", bad_checksum_png()), "unreadable"),
        (photo("big.png", b"0" * (20 * 1024 * 1024 + 1)), "too_large"),
    ],
)
def test_upload_records_a_bad_file_as_rejected_with_a_reason(user, upload, code):
    response = user.post(f"{API}/batches/{stubs.BATCH_DRAFT_ID}/uploads", upload)
    assert response.status_code == 201
    data = response.json()["data"]
    assert data["state"] == "rejected" and data["rejection_code"] == code
    assert data["rejection_message"] and data["submission_id"] is None


def test_upload_records_a_photo_over_the_pixel_limit_as_too_many_pixels(user, monkeypatch):
    monkeypatch.setattr("shared.images.MAX_IMAGE_PIXELS", 0)  # the 1x1 photo is over it
    response = user.post(f"{API}/batches/{stubs.BATCH_DRAFT_ID}/uploads", photo())
    data = response.json()["data"]
    assert data["state"] == "rejected" and data["rejection_code"] == "too_many_pixels"
    assert "40 megapixels" in data["rejection_message"]


def test_upload_needs_a_file(user):
    assert user.post(f"{API}/batches/{stubs.BATCH_DRAFT_ID}/uploads", {}).status_code == 400


def test_upload_into_a_started_batch_is_409(user):
    response = user.post(f"{API}/batches/{stubs.BATCH_PROCESSING_ID}/uploads", photo())
    assert response.status_code == 409 and error_code(response) == "BATCH_NOT_DRAFT"


# --- start -------------------------------------------------------------------


def test_start_pins_the_guideline_and_queues_every_accepted_photo(user):
    response = user.post(
        f"{API}/batches/{stubs.BATCH_DRAFT_ID}/start",
        {"context": "Spring campaign"},
        content_type="application/json",
    )
    assert response.status_code == 202
    batch = response.json()["data"]
    assert batch["status"] == "queued" and batch["context"] == "Spring campaign"
    assert batch["guideline_version_id"] == str(stubs.GUIDELINE_ID) and batch["started_at"]
    assert batch["progress"]["queued"] == 2 and batch["progress"]["rejected"] == 1


def test_start_works_without_context(user):
    response = user.post(f"{API}/batches/{stubs.BATCH_DRAFT_ID}/start")
    assert response.status_code == 202 and response.json()["data"]["context"] is None


def test_start_refuses_a_batch_with_no_accepted_photos(user):
    response = user.post(f"{API}/batches/{stubs.BATCH_EMPTY_ID}/start")
    assert response.status_code == 409 and error_code(response) == "BATCH_EMPTY"


def test_start_refuses_a_started_batch(user):
    response = user.post(f"{API}/batches/{stubs.BATCH_PROCESSING_ID}/start")
    assert response.status_code == 409 and error_code(response) == "BATCH_NOT_DRAFT"


def test_start_rejects_context_over_2000_characters(user):
    response = user.post(
        f"{API}/batches/{stubs.BATCH_DRAFT_ID}/start",
        {"context": "x" * 2001},
        content_type="application/json",
    )
    assert response.status_code == 400


# --- cancel ----------------------------------------------------------------


def test_cancel_stops_queued_photos_and_lets_running_ones_finish(user):
    response = user.post(f"{API}/batches/{stubs.BATCH_PROCESSING_ID}/cancel")
    assert response.status_code == 200
    batch = response.json()["data"]
    assert batch["status"] == "cancelling"
    assert batch["progress"]["queued"] == 0 and batch["progress"]["cancelled"] == 1
    assert batch["progress"]["processing"] == 1


def test_cancel_of_a_draft_or_finished_batch_is_409(user, admin):
    draft = user.post(f"{API}/batches/{stubs.BATCH_DRAFT_ID}/cancel")
    assert draft.status_code == 409 and error_code(draft) == "BATCH_NOT_STARTED"
    done = admin.post(f"{API}/batches/{stubs.BATCH_COMPLETED_ID}/cancel")
    assert done.status_code == 409 and error_code(done) == "BATCH_NOT_CANCELLABLE"


# --- retry failures ----------------------------------------------------------


def test_retry_failures_requeues_the_failed_photos(user):
    response = user.post(f"{API}/batches/{stubs.BATCH_PROCESSING_ID}/retry-failures")
    assert response.status_code == 202
    batch = response.json()["data"]
    assert batch["status"] == "processing"
    assert batch["progress"]["failed"] == 0 and batch["progress"]["queued"] == 2


def test_retry_failures_reopens_a_completed_batch(admin):
    response = admin.post(f"{API}/batches/{stubs.BATCH_COMPLETED_ID}/retry-failures")
    batch = response.json()["data"]
    assert response.status_code == 202 and batch["status"] == "processing"
    assert batch["finished_at"] is None
    # Both failed photos go back, including the one whose can_retry is false.
    assert batch["progress"]["failed"] == 0 and batch["progress"]["queued"] == 2


def test_no_retry_of_a_batch_photo_while_its_batch_is_cancelling(user, monkeypatch):
    photos = stubs.BATCH_PHOTOS[stubs.BATCH_PROCESSING_ID]
    run_id = next(p["run_id"] for p in photos if p["status"] == "failed")
    assert user.post(f"{API}/analysis-runs/{run_id}/retry").status_code == 202
    batch = next(b for b in stubs.BATCHES if b["id"] == stubs.BATCH_PROCESSING_ID)
    monkeypatch.setitem(batch, "status", "cancelling")
    one = user.post(f"{API}/analysis-runs/{run_id}/retry")
    assert one.status_code == 409 and error_code(one) == "BATCH_CANCELLING"
    every = user.post(f"{API}/batches/{stubs.BATCH_PROCESSING_ID}/retry-failures")
    assert every.status_code == 409 and error_code(every) == "BATCH_CANCELLING"


def test_retry_failures_is_409_when_there_is_nothing_to_retry(user, admin):
    draft = user.post(f"{API}/batches/{stubs.BATCH_DRAFT_ID}/retry-failures")
    assert draft.status_code == 409 and error_code(draft) == "BATCH_NOT_STARTED"
    nothing = admin.post(f"{API}/batches/{stubs.BATCH_ALL_DONE_ID}/retry-failures")
    assert nothing.status_code == 409 and error_code(nothing) == "NOTHING_TO_RETRY"


# --- who may change a batch ----------------------------------------------------


@pytest.mark.parametrize("action", ["start", "cancel", "retry-failures"])
def test_only_the_creator_or_an_admin_may_change_a_batch(user, admin, action):
    url = f"{API}/batches/{stubs.BATCH_COMPLETED_ID}/{action}"  # created by a teammate
    assert user.post(url).status_code == 403
    assert error_code(user.post(url)) == "FORBIDDEN"
    assert admin.post(url).status_code != 403


def test_only_the_creator_or_an_admin_may_upload(user, admin):
    url = f"{API}/batches/{stubs.BATCH_COMPLETED_ID}/uploads"
    assert user.post(url, photo()).status_code == 403
    assert admin.post(url, photo()).status_code == 409  # allowed, but the batch has started


def test_an_unknown_batch_is_404_for_every_action(user):
    for action in ("uploads", "start", "cancel", "retry-failures"):
        assert user.post(f"{API}/batches/{stubs.MISSING_ID}/{action}").status_code == 404
