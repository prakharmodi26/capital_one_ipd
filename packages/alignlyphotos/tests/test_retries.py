import pytest

from alignlyphotos import AnswerCutOff, AnswerFailed, ModelUnavailable, check_photo
from alignlyphotos.check import is_retryable
from conftest import FlakyModel


def test_timeout_then_success(card, photo_bytes):
    model = FlakyModel([ModelUnavailable("timeout"), ModelUnavailable("connection")])
    result = check_photo(photo_bytes, card, model, calls="one")
    assert result.count("meets") == 3
    assert len(model.calls) == 4  # kind check and rule call, two failures retried
    assert sum(c.tries for c in result.calls) == 4


def test_broken_json_is_retried(card, photo_bytes):
    assert check_photo(photo_bytes, card, FlakyModel(["bad_json"])).count("meets") == 3


def test_cut_off_reply_is_not_retried(card, photo_bytes):
    model = FlakyModel(["cut_off"])
    with pytest.raises(AnswerCutOff):
        check_photo(photo_bytes, card, model, max_calls=1)


def test_gives_up_after_the_retries(card, photo_bytes):
    model = FlakyModel([ModelUnavailable("timeout")] * 3)
    with pytest.raises(ModelUnavailable):
        check_photo(photo_bytes, card, model, retries=2, max_calls=1)


def test_retries_zero_means_one_try(card, photo_bytes):
    model = FlakyModel([ModelUnavailable("timeout")])
    with pytest.raises(ModelUnavailable):
        check_photo(photo_bytes, card, model, retries=0, max_calls=1)


def test_missing_settings_are_not_retried(card, photo_bytes):
    model = FlakyModel([ModelUnavailable("not_configured")] * 4)
    with pytest.raises(ModelUnavailable):
        check_photo(photo_bytes, card, model, max_calls=1)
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
    monkeypatch.setattr("alignlyphotos.check._sleep", waits.append)
    model = FlakyModel([ModelUnavailable("timeout")] * 3)
    check_photo(photo_bytes, card, model, retries=3, max_calls=1)
    assert waits == [2, 5, 10]
