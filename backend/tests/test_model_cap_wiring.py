"""Every caller of the model goes through the shared cap with its own origin (ADR 0012).

`tests/test_model_cap.py` covers the cap itself and `tests/test_vision_adapter.py` the adapter's
use of it. These tests cover the callers: the analysis worker (live and batch runs), answer-card
generation and the admin guideline test.
"""

import json
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from pydantic import SecretStr

from modules.accounts.models import User
from modules.analysis import health, pipeline
from modules.analysis.models import AnalysisRun
from modules.guidelines import tasks
from modules.submissions.models import Submission
from shared import model_cap
from shared.model_cap import CallOrigin
from shared.vision import ModelBusy
from tests.analysis_helpers import FakeModel, make_run
from tests.card_helpers import adapter_factory
from tests.test_answer_cards import FakeAdapter as CardAdapter
from tests.test_answer_cards import start as start_generation
from tests.test_api_basics import login
from tests.test_temporary_guideline_tests import FakeAdapter, image_file, with_card

pytestmark = pytest.mark.django_db
TEST_PATH = "/api/v1/guidelines/tests"
CARDS_PATH = "/api/v1/guidelines/answer-cards"


@pytest.fixture
def admin(db):
    User.objects.create_user("admin@example.com", "demo-admin", "password", role=User.Role.ADMIN)
    return login("admin@example.com")[0]


@pytest.fixture
def full_cap(settings):
    """A cap of one slot that is taken by someone else, with no waiting."""
    settings.MODEL_CALL_CAP = 1
    settings.MODEL_CALL_LIVE_RESERVE = 0
    settings.MODEL_CALL_WAIT_SECONDS = 0
    settings.MODEL_CALL_TEST_WAIT_SECONDS = 0
    with model_cap.model_slot(CallOrigin.LIVE, timeout=180):
        yield


@pytest.fixture
def model_that_would_answer(monkeypatch, settings):
    """The real adapter, with the real cap in front of a model that counts the calls it gets."""
    settings.VISION_MODEL_BASE_URL = "https://model.invalid/v1"
    settings.VISION_MODEL_NAME = "fake-model"
    settings.VISION_MODEL_API_KEY = SecretStr("fake-key")
    client = MagicMock()
    client.__enter__.return_value = client
    monkeypatch.setattr("shared.vision.OpenAI", MagicMock(return_value=client))
    return client.chat.completions.create


def fresh(run):
    return AnalysisRun.objects.get(pk=run.pk)


# --- the analysis worker -------------------------------------------------------


@pytest.mark.parametrize(
    ("source", "origin"),
    [(Submission.Source.LIVE, CallOrigin.LIVE), (Submission.Source.BATCH, CallOrigin.BATCH)],
)
def test_the_worker_calls_the_model_as_the_runs_own_origin(monkeypatch, source, origin):
    model = FakeModel()
    monkeypatch.setattr(pipeline, "QwenAdapter", adapter_factory(model))
    assert pipeline.process(make_run(source).pk) == "succeeded"
    assert model.origin == origin


def test_a_batch_photo_retried_by_hand_is_a_live_call(monkeypatch):
    model = FakeModel()
    monkeypatch.setattr(pipeline, "QwenAdapter", adapter_factory(model))
    run = make_run(Submission.Source.BATCH)
    AnalysisRun.objects.filter(pk=run.pk).update(live_retry=True)  # the Retry button
    pipeline.process(run.pk)
    assert model.origin == CallOrigin.LIVE


def test_a_full_cap_sends_the_photo_back_to_wait_and_is_not_an_outage(
    model_that_would_answer, full_cap, settings
):
    settings.MODEL_DOWN_FAILURE_THRESHOLD = 1
    run = make_run(Submission.Source.LIVE)
    assert pipeline.process(run.pk) == "queued"
    run = fresh(run)
    assert run.status == "queued" and run.retry_at is not None
    attempt = run.attempts.get()
    assert (attempt.outcome, attempt.error_code) == ("retry_scheduled", "model_busy")
    assert not health.is_down()
    model_that_would_answer.assert_not_called()  # the model itself was never asked


def test_a_busy_failure_from_the_adapter_is_the_busy_code():
    run, model = make_run(), FakeModel()
    model.fail_every_call(ModelBusy())
    pipeline.process(run.pk, model)
    assert fresh(run).attempts.get().error_code == "model_busy"


# --- answer-card generation ----------------------------------------------------


@pytest.fixture
def card_queue(monkeypatch):
    queued = []
    monkeypatch.setattr(
        tasks.compile_answer_card, "apply_async", lambda args, queue: queued.append(args)
    )
    return queued


def test_card_generation_calls_the_model_as_card_generation(admin, monkeypatch, card_queue):
    adapter = CardAdapter()
    monkeypatch.setattr(tasks, "QwenAdapter", adapter_factory(adapter))
    generation_id = start_generation(admin).json()["data"]["id"]
    tasks.compile_answer_card(*card_queue[0])
    assert adapter.origin == CallOrigin.CARD_GENERATION
    assert admin.get(f"{CARDS_PATH}/{generation_id}").json()["data"]["status"] == "succeeded"


def test_card_generation_fails_as_busy_when_the_cap_stays_full(
    admin, card_queue, model_that_would_answer, full_cap
):
    generation_id = start_generation(admin).json()["data"]["id"]
    tasks.compile_answer_card(*card_queue[0])
    body = admin.get(f"{CARDS_PATH}/{generation_id}").json()["data"]
    assert body["status"] == "failed" and body["card"] is None
    assert body["error"] == {"code": "model_busy", "message": tasks.ERRORS["model_busy"]}
    model_that_would_answer.assert_not_called()


# --- the admin guideline test (a web request) ----------------------------------


def test_the_guideline_test_calls_the_model_as_the_guideline_test(admin, monkeypatch):
    adapter = FakeAdapter()
    monkeypatch.setattr(
        "modules.analysis.temporary_test_views.QwenAdapter", adapter_factory(adapter)
    )
    assert admin.post(TEST_PATH, with_card("# Unsaved\nUse natural light")).status_code == 200
    assert adapter.origin == CallOrigin.GUIDELINE_TEST


def test_the_guideline_test_is_busy_when_the_cap_stays_full(
    admin, model_that_would_answer, full_cap
):
    response = admin.post(TEST_PATH, with_card("# Unsaved\nUse natural light"))
    assert response.status_code == 503
    error = response.json()["error"]
    assert error["code"] == "MODEL_BUSY" and "try again" in error["message"].lower()
    assert response["Retry-After"] == "5"
    model_that_would_answer.assert_not_called()


def test_the_guideline_test_answers_while_most_shared_slots_are_taken(
    admin, model_that_would_answer, settings
):
    """A batch call holds one of the two shared slots, so the test's five calls (three rules, the
    kind check and the summary) find the cap full at first. They take turns on the free slot
    within the analysis wait instead of failing the test as busy."""
    settings.MODEL_CALL_CAP = 3
    settings.MODEL_CALL_LIVE_RESERVE = 1
    settings.MODEL_CALL_WAIT_SECONDS = 5
    settings.MODEL_CALL_TEST_WAIT_SECONDS = 0
    model, lock, flight = FakeModel(), threading.Lock(), {"now": 0, "most": 0}

    def answer(*, messages, response_format, **_):
        with lock:
            flight["now"] += 1
            flight["most"] = max(flight["most"], flight["now"])
        time.sleep(0.05)
        with lock:
            flight["now"] -= 1
        schema = response_format["json_schema"]
        reply = model.complete(messages, schema["schema"], name=schema["name"])
        message = SimpleNamespace(content=reply.content)
        choice = SimpleNamespace(finish_reason="stop", message=message, logprobs=None)
        return SimpleNamespace(choices=[choice], model="fake-model", id="req")

    model_that_would_answer.side_effect = answer
    with model_cap.model_slot(CallOrigin.BATCH, timeout=180):
        response = admin.post(TEST_PATH, with_card("# Unsaved\nUse natural light"))
    assert response.status_code == 200
    answers = response.json()["data"]["analysis"]["result"]["answers"]
    assert [a["level"] for a in answers] == ["meets", "meets", "meets"]
    assert model_that_would_answer.call_count == 5
    assert flight["most"] == 1


def test_the_guideline_test_waits_a_bounded_time_for_a_slot(
    admin, model_that_would_answer, full_cap, settings
):
    import time

    settings.MODEL_CALL_TEST_WAIT_SECONDS = 0.3
    started = time.monotonic()
    response = admin.post(TEST_PATH, with_card("# Unsaved\nUse natural light"))
    assert response.status_code == 503
    assert 0.3 <= time.monotonic() - started < 5


def test_a_chat_message_is_busy_too(admin, monkeypatch):
    adapter = FakeAdapter([ModelBusy()])
    monkeypatch.setattr(
        "modules.analysis.temporary_test_views.QwenAdapter", adapter_factory(adapter)
    )
    preview = admin.post(TEST_PATH, with_card("# Unsaved\nUse natural light")).json()["data"]
    response = admin.post(
        TEST_PATH + "/messages",
        {
            "context": preview["context"],
            "file": image_file(),
            "messages": json.dumps([{"role": "user", "content": "Why?"}]),
        },
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "MODEL_BUSY"
