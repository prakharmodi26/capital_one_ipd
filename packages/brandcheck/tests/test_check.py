import base64
import io
import subprocess
import sys

import pytest
from PIL import Image

from brandcheck import InvalidCard, check_photo
from brandcheck.images import ImageRejected
from conftest import FakeModel


def test_all_100_scores_100(card, photo_bytes):
    result = check_photo(photo_bytes, card, FakeModel())
    assert result["brand_score"]["score"] == 100
    assert len(result["answers"]) == len(card["fields"])
    assert result["summary"]["sentiment"]["label"] == "positive"
    assert result["model"] == "fake-1"


def test_must_pass_miss_caps_the_score(card, photo_bytes):
    result = check_photo(photo_bytes, card, FakeModel(scores={"clear_focal_point": "50"}))
    score = result["brand_score"]
    assert score["capped"] is True
    assert score["score"] == 60
    assert score["must_pass_misses"][0]["id"] == "clear_focal_point"


def test_confidence_comes_from_the_score_token(card, photo_bytes):
    result = check_photo(photo_bytes, card, FakeModel(confidence=0.8))
    assert all(a["confidence"] == 0.8 for a in result["answers"])


def test_no_logprobs_means_no_confidence(card, photo_bytes):
    result = check_photo(photo_bytes, card, FakeModel(), logprobs=False)
    assert all(a["confidence"] is None for a in result["answers"])


def test_cannot_assess_is_not_scored(card, photo_bytes):
    result = check_photo(
        photo_bytes, card, FakeModel(scores={"aerial_photo_orientation": "not_applicable"})
    )
    answer = next(a for a in result["answers"] if a["id"] == "aerial_photo_orientation")
    assert answer["score"] is None
    assert result["brand_score"]["not_scored_count"] == 1


def test_context_reaches_the_model_and_gets_a_reply(card, photo_bytes):
    model = FakeModel()
    result = check_photo(photo_bytes, card, model, user_context="This is a live event")
    assert "live event" in model.calls[0]["messages"][1]["content"][0]["text"]
    assert result["summary"]["response_to_user"]


def test_summary_can_be_skipped(card, photo_bytes):
    model = FakeModel()
    result = check_photo(photo_bytes, card, model, summary=False)
    assert result["summary"] is None
    assert [c["name"] for c in model.calls] == ["full_card"]


def test_photo_is_shrunk_before_the_model_sees_it(card, photo_bytes):
    model = FakeModel()
    check_photo(photo_bytes, card, model)
    url = model.calls[0]["messages"][1]["content"][1]["image_url"]["url"]
    sent = Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1])))
    assert max(sent.size) == 1024


def test_photo_can_be_a_path(card, photo_bytes, tmp_path):
    path = tmp_path / "photo.jpg"
    path.write_bytes(photo_bytes)
    assert check_photo(path, card, FakeModel())["brand_score"]["score"] == 100


def test_broken_card_is_refused(card, photo_bytes):
    del card["fields"][0]["anchors"]
    with pytest.raises(InvalidCard):
        check_photo(photo_bytes, card, FakeModel())


def test_non_image_is_refused(card):
    with pytest.raises(ImageRejected):
        check_photo(b"not an image", card, FakeModel())


def test_package_does_not_need_django():
    code = "import sys, brandcheck, brandcheck.cli; assert 'django' not in sys.modules"
    subprocess.run([sys.executable, "-c", code], check=True)
