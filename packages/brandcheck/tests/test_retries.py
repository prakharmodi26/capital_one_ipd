import pytest

from brandcheck import ModelUnavailable, check_photo
from brandcheck.analysis import AnswerCutOff, AnswerFailed
from brandcheck.check import is_retryable
from conftest import FlakyModel


def test_timeout_then_success(card, photo_bytes):
    model = FlakyModel([ModelUnavailable("timeout"), ModelUnavailable("connection")])
    result = check_photo(photo_bytes, card, model, summary=False)
    assert result["brand_score"]["score"] == 100
    assert len(model.calls) == 3


def test_broken_json_is_retried(card, photo_bytes):
    model = FlakyModel(["bad_json"])
    assert check_photo(photo_bytes, card, model, summary=False)["brand_score"]["score"] == 100


def test_summary_call_is_retried_too(card, photo_bytes):
    model = FlakyModel([])
    # the card call works, the summary call fails once with a busy server
    original = model.complete

    def complete(messages, schema, **kwargs):
        if kwargs.get("name") == "photo_summary" and not getattr(model, "_failed", False):
            model._failed = True
            raise ModelUnavailable("http", 503)
        return original(messages, schema, **kwargs)

    model.complete = complete
    assert check_photo(photo_bytes, card, model)["summary"] is not None


def test_gives_up_after_the_retries(card, photo_bytes):
    model = FlakyModel([ModelUnavailable("timeout")] * 5)
    with pytest.raises(ModelUnavailable):
        check_photo(photo_bytes, card, model, summary=False, retries=2)
    assert len(model.calls) == 3


def test_retries_zero_means_one_try(card, photo_bytes):
    model = FlakyModel([ModelUnavailable("timeout")])
    with pytest.raises(ModelUnavailable):
        check_photo(photo_bytes, card, model, summary=False, retries=0)
    assert len(model.calls) == 1


def test_missing_settings_are_not_retried(card, photo_bytes):
    model = FlakyModel([ModelUnavailable("not_configured")] * 3)
    with pytest.raises(ModelUnavailable):
        check_photo(photo_bytes, card, model, summary=False)
    assert len(model.calls) == 1


@pytest.mark.parametrize(
    "exc, retry",
    [
        (ModelUnavailable("http", 503), True),
        (ModelUnavailable("http", 429), True),
        (ModelUnavailable("http", 400), False),
        (ModelUnavailable("http", 401), False),
        (ModelUnavailable("timeout"), True),
        (ModelUnavailable("bad_finish"), True),
        (ModelUnavailable("not_configured"), False),
        (AnswerFailed("bad"), True),
        (AnswerCutOff("cut"), False),
        (ValueError("x"), False),
    ],
)
def test_what_gets_retried(exc, retry):
    assert is_retryable(exc) is retry


def test_waits_longer_each_retry(card, photo_bytes, monkeypatch):
    waits = []
    monkeypatch.setattr("brandcheck.check._sleep", waits.append)
    model = FlakyModel([ModelUnavailable("timeout")] * 3)
    check_photo(photo_bytes, card, model, summary=False, retries=3)
    assert waits == [2, 5, 10]
