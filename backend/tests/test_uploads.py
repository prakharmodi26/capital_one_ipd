"""Backlog 4.16 to 4.19: originals go to object storage, rows go to Postgres, downloads stream."""

import io
from unittest import mock

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from botocore.stub import Stubber
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from PIL import Image

from modules.analysis.models import AnalysisRun
from modules.guidelines.models import GuidelineVersion
from modules.submissions.models import ImageBlob, Submission
from modules.submissions.services import original_key
from shared.storage import MemoryStorage, S3Storage, StorageUnavailable, StoredObjectMissing
from tests.card_helpers import card_for
from tests.test_api_basics import login

API = "/api/v1"
GUIDELINE = "# Photos\n- Use daylight."
pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def accounts(db):
    from modules.accounts.models import User

    User.objects.create_user("user@example.com", "demo-user", "password")
    User.objects.create_user("admin@example.com", "demo-admin", "password", role=User.Role.ADMIN)


@pytest.fixture
def user():
    return login("user@example.com")[0]


@pytest.fixture
def active_guideline():
    admin = login("admin@example.com")[0]
    response = admin.post(
        f"{API}/guidelines/versions",
        {
            "markdown": GUIDELINE,
            "expected_sequence": 0,
            "answer_card": card_for(GUIDELINE),
        },
        content_type="application/json",
    )
    assert response.status_code == 201
    return GuidelineVersion.objects.get(pk=response.json()["data"]["id"])


def noisy_jpeg(size=(300, 300)):
    """A detailed JPEG, big enough that cutting it short leaves a valid-looking header."""
    output = io.BytesIO()
    Image.effect_noise(size, 60).convert("RGB").save(output, format="JPEG")
    return output.getvalue()


def image_bytes(fmt="PNG", color="white", size=(30, 20)):
    output = io.BytesIO()
    Image.new("RGB", size, color).save(output, format=fmt)
    return output.getvalue()


def bad_checksum_png():
    """A PNG that opens fine but whose IDAT checksum is wrong, so Pillow's verify fails."""
    data = bytearray(image_bytes())
    start = data.index(b"IDAT")
    length = int.from_bytes(data[start - 4 : start], "big")
    data[start + 4 + length] ^= 0xFF
    return bytes(data)


def upload(name="photo.png", data=None, content_type="image/png"):
    return SimpleUploadedFile(name, data if data is not None else image_bytes(), content_type)


def post(client, file):
    return client.post(f"{API}/submissions", {"file": file})


# ---------- 4.17: upload stores the original and the rows ----------


def test_upload_stores_the_original_and_creates_rows(user, active_guideline):
    data = image_bytes(size=(30, 20))
    response = post(user, upload(data=data))
    assert response.status_code == 202
    body = response.json()["data"]
    assert body["status"] == "queued"
    assert body["submission_id"] != body["run_id"]

    submission = Submission.objects.get(pk=body["submission_id"])
    blob = submission.image_blob
    assert submission.source == Submission.Source.LIVE
    assert submission.original_filename == "photo.png"
    assert submission.uploaded_by.email == "user@example.com"
    assert (blob.mime_type, blob.width, blob.height, blob.size_bytes) == (
        "image/png",
        30,
        20,
        len(data),
    )
    assert blob.original_key == original_key(blob.sha256, ".png")
    # The bytes are in the bucket, not in Postgres.
    assert MemoryStorage.objects[blob.original_key] == (data, "image/png")

    run = AnalysisRun.objects.get(pk=body["run_id"])
    assert run.submission_id == submission.pk
    assert run.status == AnalysisRun.Status.QUEUED
    assert run.guideline_version_id == active_guideline.pk


def test_jpeg_uploads_keep_their_type(user, active_guideline):
    response = post(user, upload("shot.jpeg", image_bytes("JPEG"), "image/jpeg"))
    assert response.status_code == 202
    blob = Submission.objects.get().image_blob
    assert blob.mime_type == "image/jpeg"
    assert blob.original_key.endswith(".jpg")


def test_the_same_photo_twice_is_stored_once_with_two_submissions(user, active_guideline):
    data = image_bytes(color="red")
    first = post(user, upload("a.png", data)).json()["data"]
    second = post(user, upload("b.png", data)).json()["data"]
    assert first["submission_id"] != second["submission_id"]
    assert ImageBlob.objects.count() == 1
    originals = [key for key in MemoryStorage.objects if key.startswith("originals/")]
    derived = [key for key in MemoryStorage.objects if key.startswith("derived/")]
    assert len(originals) == 1
    assert len(derived) == 3  # model copy, its facts and the thumbnail: made once, shared
    names = set(Submission.objects.values_list("original_filename", flat=True))
    assert names == {"a.png", "b.png"}


def test_the_run_is_queued_on_the_live_queue_after_commit(
    user, active_guideline, django_capture_on_commit_callbacks
):
    with mock.patch("modules.analysis.services.run_analysis.apply_async") as send:
        with django_capture_on_commit_callbacks(execute=True):
            body = post(user, upload()).json()["data"]
    send.assert_called_once_with(args=[body["run_id"]], queue="live")


def test_upload_needs_an_active_guideline(user):
    response = post(user, upload())
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "NO_ACTIVE_GUIDELINE"
    assert MemoryStorage.objects == {}
    assert Submission.objects.count() == 0


@pytest.mark.parametrize(
    "name,data,content_type",
    [
        ("fake.png", b"\x89PNG\r\n\x1a\n" + b"0" * 32, "image/png"),  # header only
        ("photo.png", image_bytes("JPEG"), "image/png"),  # JPEG bytes named .png
        ("photo.gif", image_bytes("GIF"), "image/gif"),  # not allowed at all
        ("photo.png", image_bytes()[:40], "image/png"),  # cut off part way
        ("photo.jpg", noisy_jpeg()[:2000], "image/jpeg"),  # header fine, pixels cut off
        ("photo.png", bad_checksum_png(), "image/png"),  # a chunk checksum is wrong
    ],
    ids=["header_only", "wrong_format", "gif", "truncated_png", "truncated_jpeg", "bad_crc"],
)
def test_files_that_are_not_real_images_are_refused(
    user, active_guideline, name, data, content_type
):
    response = post(user, upload(name, data, content_type))
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"
    assert MemoryStorage.objects == {}
    assert Submission.objects.count() == 0


def test_storage_down_on_upload_is_503_and_saves_nothing(user, active_guideline):
    with mock.patch.object(MemoryStorage, "put", side_effect=StorageUnavailable):
        response = post(user, upload())
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "STORAGE_UNAVAILABLE"
    assert ImageBlob.objects.count() == 0
    assert Submission.objects.count() == 0


def test_the_storage_key_is_never_sent_to_the_browser(user, active_guideline):
    response = post(user, upload())
    blob = ImageBlob.objects.get()
    assert blob.original_key not in response.content.decode()
    assert blob.sha256 not in response.content.decode()


# ---------- 4.18: download streams the stored original ----------


def test_download_streams_the_exact_original(user, active_guideline):
    data = image_bytes("JPEG", color="blue")
    submission_id = post(user, upload("beach.jpg", data, "image/jpeg")).json()["data"][
        "submission_id"
    ]
    response = user.get(f"{API}/submissions/{submission_id}/download")
    assert response.status_code == 200
    assert response["Content-Type"] == "image/jpeg"
    assert response["Content-Disposition"] == 'attachment; filename="beach.jpg"'
    assert b"".join(response.streaming_content) == data


@pytest.mark.parametrize("accept", ["image/jpeg", "image/png", "application/json", "*/*"])
def test_download_works_whatever_the_client_accepts(user, active_guideline, accept):
    data = image_bytes()
    submission_id = post(user, upload(data=data)).json()["data"]["submission_id"]
    response = user.get(f"{API}/submissions/{submission_id}/download", HTTP_ACCEPT=accept)
    assert response.status_code == 200
    assert b"".join(response.streaming_content) == data


def test_download_errors_are_still_json_when_an_image_is_asked_for(user, active_guideline):
    submission_id = post(user, upload()).json()["data"]["submission_id"]
    MemoryStorage.objects.clear()
    response = user.get(f"{API}/submissions/{submission_id}/download", HTTP_ACCEPT="image/jpeg")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_download_of_a_missing_object_is_404(user, active_guideline):
    submission_id = post(user, upload()).json()["data"]["submission_id"]
    MemoryStorage.objects.clear()
    response = user.get(f"{API}/submissions/{submission_id}/download")
    assert response.status_code == 404


def test_download_when_storage_is_down_is_503(user, active_guideline):
    submission_id = post(user, upload()).json()["data"]["submission_id"]
    with mock.patch.object(MemoryStorage, "open", side_effect=StorageUnavailable):
        response = user.get(f"{API}/submissions/{submission_id}/download")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "STORAGE_UNAVAILABLE"


def test_signed_out_users_cannot_upload_or_download(user, active_guideline):
    submission_id = post(user, upload()).json()["data"]["submission_id"]
    anonymous = Client()
    assert post(anonymous, upload()).status_code == 401
    assert anonymous.get(f"{API}/submissions/{submission_id}/download").status_code == 401


# ---------- 4.16: the S3 adapter talks to the bucket correctly ----------


@pytest.fixture
def s3(settings):
    from pydantic import SecretStr

    settings.STORAGE_BUCKET = "brand-images"
    settings.STORAGE_ENDPOINT_URL = "http://minio.invalid:9000"
    settings.STORAGE_SECRET_KEY = SecretStr("secret")
    storage = S3Storage()
    with Stubber(storage.client) as stubber:
        yield storage, stubber


def test_s3_put_sends_bucket_key_and_type(s3):
    storage, stubber = s3
    stubber.add_response(
        "put_object",
        {},
        {
            "Bucket": "brand-images",
            "Key": "originals/ab/x.png",
            "Body": b"img",
            "ContentType": "image/png",
        },
    )
    storage.put("originals/ab/x.png", b"img", "image/png")
    stubber.assert_no_pending_responses()


def test_s3_missing_key_and_errors_are_told_apart(s3):
    storage, stubber = s3
    stubber.add_client_error("get_object", service_error_code="NoSuchKey", http_status_code=404)
    with pytest.raises(StoredObjectMissing):
        storage.open("originals/ab/gone.png")
    stubber.add_client_error("get_object", service_error_code="AccessDenied", http_status_code=403)
    with pytest.raises(StorageUnavailable):
        storage.open("originals/ab/x.png")


def test_s3_check_fails_when_the_bucket_is_missing(s3):
    storage, stubber = s3
    stubber.add_client_error("head_bucket", service_error_code="404", http_status_code=404)
    with pytest.raises(StorageUnavailable):
        storage.check()


def test_s3_unreachable_endpoint_is_storage_unavailable(s3):
    storage, _ = s3
    error = EndpointConnectionError(endpoint_url="http://minio.invalid:9000")
    with mock.patch.object(storage.client, "put_object", side_effect=error):
        with pytest.raises(StorageUnavailable):
            storage.put("k", b"x", "image/png")
    with mock.patch.object(
        storage.client, "head_bucket", side_effect=ClientError({}, "HeadBucket")
    ):
        with pytest.raises(StorageUnavailable):
            storage.check()
