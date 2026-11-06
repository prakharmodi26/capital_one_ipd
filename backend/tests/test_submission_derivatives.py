"""Uploads make the thumbnail and the model copy once per image; refused uploads store nothing."""

import io
import json

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from modules.accounts.models import User
from modules.analysis.models import AnalysisRun
from modules.guidelines.models import ActiveGuideline, GuidelineVersion
from modules.submissions import derivatives, services
from modules.submissions.models import ImageBlob, Submission
from shared import image_prep
from shared.api.exceptions import Conflict
from shared.storage import MemoryStorage, StoredObjectMissing
from tests.card_helpers import card_for
from tests.test_api_basics import login
from tests.test_uploads import image_bytes, post, upload

pytestmark = pytest.mark.django_db
GUIDELINE = "# Photos\n- Use daylight."


@pytest.fixture(autouse=True)
def accounts(db):
    User.objects.create_user("user@example.com", "demo-user", "password")
    User.objects.create_user("admin@example.com", "demo-admin", "password", role="admin")


@pytest.fixture
def user():
    return login("user@example.com")[0]


@pytest.fixture
def active_guideline():
    admin = login("admin@example.com")[0]
    response = admin.post(
        "/api/v1/guidelines/versions",
        {"markdown": GUIDELINE, "expected_sequence": 0, "answer_card": card_for(GUIDELINE)},
        content_type="application/json",
    )
    assert response.status_code == 201
    return GuidelineVersion.objects.get(pk=response.json()["data"]["id"])


def big_photo():
    output = io.BytesIO()
    Image.effect_noise((2400, 1600), 60).convert("RGB").save(output, format="JPEG")
    return output.getvalue()


def test_an_upload_stores_a_thumbnail_and_the_model_copy(user, active_guideline):
    data = big_photo()
    response = post(user, upload("big.jpg", data, "image/jpeg"))
    assert response.status_code == 202
    blob = Submission.objects.get().image_blob
    assert set(blob.derived_keys) == {
        derivatives.model_copy_name(),
        f"{derivatives.model_copy_name()}:facts",
        derivatives.thumbnail_name(),
    }
    thumb = Image.open(
        io.BytesIO(MemoryStorage.objects[blob.derived_keys[derivatives.thumbnail_name()]][0])
    )
    assert thumb.format == "JPEG" and max(thumb.size) == 320
    model = Image.open(
        io.BytesIO(MemoryStorage.objects[blob.derived_keys[derivatives.model_copy_name()]][0])
    )
    assert model.format == "JPEG" and max(model.size) == 1024
    facts = json.loads(
        MemoryStorage.objects[blob.derived_keys[f"{derivatives.model_copy_name()}:facts"]][0]
    )
    assert facts["metadata"]["width"] == 2400 and facts["info"]["prep_version"] == "prep-1"
    # The original is untouched: derivatives are extra objects.
    assert MemoryStorage.objects[blob.original_key][0] == data


def test_the_same_photo_is_prepared_once(user, active_guideline, monkeypatch):
    calls = []
    original = image_prep.prepare
    monkeypatch.setattr(image_prep, "prepare", lambda *a, **k: calls.append(1) or original(*a, **k))
    data = image_bytes(color="red")
    post(user, upload("a.png", data))
    post(user, upload("b.png", data))
    assert len(calls) == 1
    assert Submission.objects.count() == 2 and ImageBlob.objects.count() == 1


def test_a_changed_setting_makes_a_new_model_copy_instead_of_reusing_a_stale_one(
    user,
    active_guideline,
    settings,
):
    post(user, upload("a.png", image_bytes(size=(900, 900))))
    blob = ImageBlob.objects.get()
    first = derivatives.model_copy_for(blob)
    assert max(Image.open(io.BytesIO(first.jpeg)).size) == 900
    settings.VISION_MODEL_IMAGE_MAX_SIDE = 512
    second = derivatives.model_copy_for(blob)
    assert max(Image.open(io.BytesIO(second.jpeg)).size) == 512
    blob.refresh_from_db()
    assert any(":512:" in name for name in blob.derived_keys)  # both copies are kept by name


def test_a_lost_model_copy_is_made_again_from_the_original(user, active_guideline):
    post(user, upload("a.png", image_bytes(size=(80, 60))))
    blob = ImageBlob.objects.get()
    del MemoryStorage.objects[blob.derived_keys[derivatives.model_copy_name()]]
    copy = derivatives.model_copy_for(blob)
    assert Image.open(io.BytesIO(copy.jpeg)).size == (80, 60)
    assert blob.derived_keys[derivatives.model_copy_name()] in MemoryStorage.objects


def test_a_photo_stored_before_thumbnails_existed_gets_one_when_asked(user, active_guideline):
    post(user, upload("a.png", image_bytes(size=(800, 400))))
    blob = ImageBlob.objects.get()
    for key in list(blob.derived_keys.values()):
        del MemoryStorage.objects[key]
    ImageBlob.objects.filter(pk=blob.pk).update(derived_keys={})
    blob.refresh_from_db()
    assert max(Image.open(io.BytesIO(derivatives.thumbnail_for(blob))).size) == 320
    blob.refresh_from_db()
    assert derivatives.thumbnail_name() in blob.derived_keys


def test_a_missing_original_is_reported_not_hidden(user, active_guideline):
    post(user, upload("a.png", image_bytes()))
    blob = ImageBlob.objects.get()
    ImageBlob.objects.filter(pk=blob.pk).update(derived_keys={})
    blob.refresh_from_db()
    del MemoryStorage.objects[blob.original_key]
    with pytest.raises(StoredObjectMissing):
        derivatives.model_copy_for(blob)


def test_an_image_prep_cannot_read_is_refused_and_nothing_is_saved(
    user,
    active_guideline,
    monkeypatch,
):
    def refuse(*args, **kwargs):
        raise image_prep.ImageRejected("unreadable")

    monkeypatch.setattr(image_prep, "prepare", refuse)
    response = post(user, upload())
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"
    assert not Submission.objects.exists() and not AnalysisRun.objects.exists()


# ---------- context and the card requirement ----------


def test_context_is_stored_with_the_run_exactly_as_submitted(active_guideline):
    actor = User.objects.get(email="user@example.com")
    context = "  Spring campaign. Is it bright enough?\nThanks <<<  "
    _, run = services.create_live_submission(upload=upload(), actor=actor, context=context)
    assert AnalysisRun.objects.get(pk=run.pk).context == context
    _, plain = services.create_live_submission(upload=upload(), actor=actor)
    assert AnalysisRun.objects.get(pk=plain.pk).context == ""


def test_context_over_two_thousand_characters_is_refused_by_the_service(active_guideline):
    actor = User.objects.get(email="user@example.com")
    with pytest.raises(ValueError):
        services.create_live_submission(upload=upload(), actor=actor, context="x" * 2001)
    services.create_live_submission(upload=upload(), actor=actor, context="x" * 2000)


def test_an_upload_is_refused_when_the_active_guideline_has_no_card(user):
    admin = User.objects.get(email="admin@example.com")
    version = GuidelineVersion.objects.create(
        sequence=1, markdown="# Old", content_hash="h" * 64, contract_version="1",
        answer_card=None, created_by=admin,
    )  # fmt: skip
    ActiveGuideline.objects.create(guideline_version=version)
    response = post(user, upload())
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "NO_ANSWER_CARD"
    assert not Submission.objects.exists() and not ImageBlob.objects.exists()
    assert MemoryStorage.objects == {}  # nothing was stored either


def test_the_card_check_comes_after_the_file_checks(user):
    admin = User.objects.get(email="admin@example.com")
    version = GuidelineVersion.objects.create(
        sequence=1, markdown="# Old", content_hash="h" * 64, contract_version="1",
        answer_card=None, created_by=admin,
    )  # fmt: skip
    ActiveGuideline.objects.create(guideline_version=version)
    response = post(user, SimpleUploadedFile("x.png", b"not an image", "image/png"))
    assert response.status_code == 415


def test_no_active_guideline_still_has_its_own_error(user):
    response = post(user, upload())
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "NO_ACTIVE_GUIDELINE"


def test_conflict_helper_is_the_409_used_for_no_answer_card():
    assert Conflict("NO_ANSWER_CARD").status_code == 409
