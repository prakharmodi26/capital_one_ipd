"""Upload rate limits per user (ADR 0014): live uploads plus Retry presses, and batch uploads."""

import logging
import time
from unittest.mock import patch

import pytest
from django.core.cache import cache

from tests.batch_helpers import (
    API,
    client_for,
    collect_sends,
    ensure_guideline,
    make_batch,
    make_user,
    photo,
    set_status,
)

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def stub_queue():
    """A live upload sends its run to the queue; no broker runs in these tests."""
    _, patcher = collect_sends()
    yield
    patcher.stop()


@pytest.fixture
def owner():
    return make_user("owner")


@pytest.fixture
def mine(owner):
    return client_for(owner)


@pytest.fixture(autouse=True)
def guideline():
    return ensure_guideline()


def limits(settings, *, live=30, batch=600, window=60):
    settings.UPLOAD_THROTTLE = {"live_limit": live, "batch_limit": batch, "window_seconds": window}


def live_upload(client, **kwargs):
    return client.post(f"{API}/submissions", photo(**kwargs))


def batch_upload(client, batch, **kwargs):
    return client.post(f"{API}/batches/{batch.pk}/uploads", photo(**kwargs))


def retry(client, run):
    return client.post(f"{API}/analysis-runs/{run.pk}/retry")


def failed_run(owner):
    batch, runs = make_batch(owner, photos=1)
    return set_status(runs[0], "failed")


def assert_rate_limited(response, *, window=60):
    assert response.status_code == 429
    error = response.json()["error"]
    assert error["code"] == "RATE_LIMITED" and error["message"] and error["request_id"]
    assert 1 <= int(response["Retry-After"]) <= window


# ---------- the numbers ----------


def test_the_defaults_are_30_live_and_600_batch_uploads_a_minute(settings):
    assert settings.UPLOAD_THROTTLE == {
        "live_limit": 30,
        "batch_limit": 600,
        "window_seconds": 60,
    }


# ---------- live uploads and retries ----------


def test_the_31st_live_upload_in_a_minute_is_429_with_retry_after(mine):
    for number in range(30):
        assert live_upload(mine).status_code == 202, number
    response = live_upload(mine)
    assert_rate_limited(response)
    message = response.json()["error"]["message"]
    assert message.startswith("Too many uploads. Try again shortly.")


def test_retry_presses_count_against_the_live_limit_together_with_uploads(mine, owner, settings):
    limits(settings, live=4)
    runs = [failed_run(owner) for _ in range(2)]
    assert live_upload(mine).status_code == 202
    assert live_upload(mine).status_code == 202
    assert retry(mine, runs[0]).status_code == 202
    assert retry(mine, runs[1]).status_code == 202
    assert_rate_limited(live_upload(mine))
    refused = retry(mine, failed_run(owner))
    assert_rate_limited(refused)


def test_a_refused_retry_changes_nothing(mine, owner, settings):
    limits(settings, live=1)
    run = failed_run(owner)
    assert live_upload(mine).status_code == 202
    assert_rate_limited(retry(mine, run))
    run.refresh_from_db()
    assert run.status == "failed"
    assert retry(client_for(make_user("fresh-admin", admin=True)), run).status_code == 202


def test_a_retry_press_counts_even_when_it_ends_in_409(mine, owner, settings):
    limits(settings, live=2)
    batch, runs = make_batch(owner, photos=1)  # a queued run, not a failed one
    assert retry(mine, runs[0]).status_code == 409
    assert retry(mine, runs[0]).status_code == 409
    assert_rate_limited(retry(mine, runs[0]))


def test_an_invalid_live_upload_counts_too(mine, settings):
    limits(settings, live=2)
    assert mine.post(f"{API}/submissions", {}).status_code == 400
    assert live_upload(mine, name="x.txt", data=b"x", content_type="text/plain").status_code == 415
    assert_rate_limited(live_upload(mine))


# ---------- batch uploads ----------


def test_batch_uploads_are_limited_separately(mine, owner, settings):
    limits(settings, batch=3)
    batch, _ = make_batch(owner, photos=0, started=False)
    assert [batch_upload(mine, batch).status_code for _ in range(3)] == [201, 201, 201]
    refused = batch_upload(mine, batch)
    assert_rate_limited(refused)
    assert batch.submissions.count() == 3  # the refused photo was not taken
    assert live_upload(mine).status_code == 202  # the live budget is untouched


def test_the_default_batch_limit_is_600_a_minute(mine, owner, settings):
    limits(settings, batch=600)
    batch, _ = make_batch(owner, photos=0, started=False)
    cache.set(f"upload_rate:batch:{owner.pk}", 599, 60)
    cache.set(f"upload_rate:batch:{owner.pk}:started", time.time(), 60)
    assert batch_upload(mine, batch).status_code == 201  # the 600th
    assert_rate_limited(batch_upload(mine, batch))  # the 601st


def test_rejected_files_and_refusals_count_as_uploads_too(mine, owner, settings):
    limits(settings, batch=3)
    batch, _ = make_batch(owner, photos=0, started=False)
    assert batch_upload(mine, batch, name="x.txt", data=b"x", content_type="text/plain")
    started, _ = make_batch(owner, photos=1)
    assert batch_upload(mine, started).status_code == 409  # not a draft, but it was a request
    assert mine.post(f"{API}/batches/{batch.pk}/uploads", {}).status_code == 400
    assert_rate_limited(batch_upload(mine, batch))


def test_live_uploads_do_not_use_up_the_batch_budget(mine, owner, settings):
    limits(settings, live=2, batch=2)
    batch, _ = make_batch(owner, photos=0, started=False)
    assert live_upload(mine).status_code == 202 and live_upload(mine).status_code == 202
    assert_rate_limited(live_upload(mine))
    assert batch_upload(mine, batch).status_code == 201


# ---------- who is counted, and when it resets ----------


def test_each_user_has_their_own_budget(mine, owner, settings):
    limits(settings, live=1, batch=1)
    other = client_for(make_user("other"))
    assert live_upload(mine).status_code == 202
    assert_rate_limited(live_upload(mine))
    assert live_upload(other).status_code == 202
    batch, _ = make_batch(owner, photos=0, started=False)
    admin = client_for(make_user("boss", admin=True))
    assert batch_upload(admin, batch).status_code == 201  # an admin has a budget like anyone
    assert_rate_limited(batch_upload(admin, batch))
    assert batch_upload(mine, batch).status_code == 201


def test_signed_out_requests_are_refused_before_they_are_counted(client, settings):
    limits(settings, live=1)
    assert client.post(f"{API}/submissions", photo()).status_code == 401
    assert client.post(f"{API}/submissions", photo()).status_code == 401
    assert cache.get("upload_rate:live:None") is None


def test_retry_after_counts_down_and_the_window_starts_again(mine, settings, monkeypatch):
    limits(settings, live=1, window=60)
    clock = [time.time()]
    monkeypatch.setattr(time, "time", lambda: clock[0])  # the cache expires keys by this clock too
    assert live_upload(mine).status_code == 202  # the window starts here
    clock[0] += 20
    assert int(live_upload(mine)["Retry-After"]) == 40
    clock[0] += 39
    assert int(live_upload(mine)["Retry-After"]) == 1
    clock[0] += 2
    assert live_upload(mine).status_code == 202  # a new window
    assert_rate_limited(live_upload(mine))


# ---------- the cache is down ----------


@pytest.mark.parametrize("scope", ["live", "batch"])
def test_uploads_are_allowed_and_a_warning_is_logged_when_the_cache_is_down(
    mine, owner, settings, caplog, scope
):
    limits(settings, live=1, batch=1)
    batch, _ = make_batch(owner, photos=0, started=False)
    with (
        patch("shared.api.upload_throttle.cache") as broken,
        caplog.at_level(logging.WARNING, logger="shared.api.upload_throttle"),
    ):
        broken.add.side_effect = ConnectionError("redis is down")
        for _ in range(3):  # far more than the limit of 1
            if scope == "live":
                assert live_upload(mine).status_code == 202
            else:
                assert batch_upload(mine, batch).status_code == 201
    assert "Upload rate limit skipped: cache unavailable" in caplog.text


def test_a_cache_that_fails_halfway_also_fails_open(mine, settings, caplog):
    limits(settings, live=1)
    with (
        patch("shared.api.upload_throttle.cache") as broken,
        caplog.at_level(logging.WARNING, logger="shared.api.upload_throttle"),
    ):
        broken.add.return_value = True
        broken.incr.side_effect = ConnectionError("redis went away")
        assert live_upload(mine).status_code == 202
        assert live_upload(mine).status_code == 202
    assert "cache unavailable" in caplog.text
