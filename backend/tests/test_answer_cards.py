"""Answer-card generation (backlog 9.1): compiler, contract checks and the two endpoints."""

import copy
import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from modules.guidelines import answer_cards, cards, compiler, tasks
from shared.model_cap import CallOrigin
from shared.vision import ModelBudgetExceeded, ModelReply, ModelUnavailable, QwenAdapter
from tests.card_helpers import adapter_factory
from tests.test_api_basics import login

FIXTURES = Path(__file__).parent / "fixtures"
MARKDOWN = (FIXTURES / "guideline-v3.md").read_text(encoding="utf-8")
SAMPLE_CARD = json.loads((FIXTURES / "answer-card-v3.json").read_text(encoding="utf-8"))
# What the model returns: the card without the parts code adds.
MODEL_OUTPUT = {k: SAMPLE_CARD[k] for k in ("fields", "mood_axes", "not_compiled")}
PATH = "/api/v1/guidelines/answer-cards"


class FakeAdapter:
    """Returns queued replies in order. A reply may be a dict, raw text, or an exception."""

    def __init__(self, *replies):
        self.replies = list(replies) or [MODEL_OUTPUT]
        self.calls = []

    def complete(self, messages, schema, **kwargs):
        self.calls.append({"messages": messages, "schema": schema, **kwargs})
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        text = reply if isinstance(reply, str) else json.dumps(reply)
        return ModelReply(text, "fake-qwen", "fake-qwen")


def broken_output():
    """Valid JSON that breaks the card contract: two criteria share an id."""
    output = copy.deepcopy(MODEL_OUTPUT)
    output["fields"][1]["id"] = output["fields"][0]["id"]
    return output


# ---------- compiler ----------


def test_compile_adds_code_owned_parts_and_validates():
    adapter = FakeAdapter()
    result = compiler.compile_card(MARKDOWN, adapter)
    card = result["card"]
    assert result["attempts"] == 1
    assert card["card_version"] == cards.CARD_VERSION
    assert card["guideline_hash"] == cards.guideline_hash(MARKDOWN)
    assert card["photo_summary"] == cards.PHOTO_SUMMARY
    assert cards.validate_card(card, MARKDOWN) == []
    assert result["quote_warnings"] == []


def test_compile_asks_for_a_long_answer_with_the_compile_timeout(settings):
    settings.VISION_MODEL_COMPILE_TIMEOUT_SECONDS = 321
    adapter = FakeAdapter()
    compiler.compile_card(MARKDOWN, adapter)
    call = adapter.calls[0]
    assert call["name"] == "answer_card"
    assert call["max_tokens"] == compiler.MAX_OUTPUT_TOKENS
    assert call["timeout"] == 321
    assert call["schema"] == cards.COMPILE_SCHEMA
    assert call["messages"][0] == {"role": "system", "content": compiler.SYSTEM}
    assert "<<<" in call["messages"][1]["content"]


def test_compile_retries_once_with_the_problems():
    adapter = FakeAdapter(broken_output(), MODEL_OUTPUT)
    result = compiler.compile_card(MARKDOWN, adapter)
    assert result["attempts"] == 2
    retry_prompt = adapter.calls[1]["messages"][1]["content"]
    assert "Your previous card was rejected" in retry_prompt
    assert "duplicate ids in fields" in retry_prompt


def test_compile_retries_after_text_that_is_not_json():
    adapter = FakeAdapter("not json at all", MODEL_OUTPUT)
    assert compiler.compile_card(MARKDOWN, adapter)["attempts"] == 2


def test_compile_gives_up_after_two_invalid_cards():
    with pytest.raises(compiler.CompileFailed) as failed:
        compiler.compile_card(MARKDOWN, FakeAdapter(broken_output(), broken_output()))
    assert any("duplicate ids" in p for p in failed.value.problems)


def test_compile_refuses_a_guideline_that_is_too_long():
    adapter = FakeAdapter()
    with pytest.raises(ValueError):
        compiler.compile_card("x" * (compiler.MAX_MARKDOWN_CHARS + 1), adapter)
    assert adapter.calls == []


def test_card_from_other_text_fails_the_hash_check():
    card = compiler.compile_card(MARKDOWN, FakeAdapter())["card"]
    problems = cards.validate_card(card, MARKDOWN + "\nOne more rule.")
    assert any("guideline_hash mismatch" in p for p in problems)
    # Line endings and outer whitespace do not count as a change.
    assert cards.validate_card(card, "\n" + MARKDOWN.replace("\n", "\r\n") + "  ") == []


def test_old_cards_are_converted_to_the_current_shape():
    old = copy.deepcopy(SAMPLE_CARD)
    old["card_version"] = "card-meta-1"
    del old["photo_summary"]
    field = old["fields"][0]
    field["importance"] = "must"
    del field["weight"]
    assert cards.validate_card(old) != []
    assert cards.validate_card(cards.normalize_card(old), MARKDOWN) == []


def test_adapter_passes_name_tokens_and_timeout(monkeypatch, settings):
    from pydantic import SecretStr

    settings.VISION_MODEL_BASE_URL = "https://qwen.invalid/v1"
    settings.VISION_MODEL_API_KEY = SecretStr("fake-key")
    settings.VISION_MODEL_NAME = "fake-qwen"
    client = MagicMock()
    client.__enter__.return_value = client
    reply = client.chat.completions.create.return_value
    reply.choices[0].finish_reason = "stop"
    reply.choices[0].message.content = "{}"
    reply.model = "fake-qwen"
    constructor = MagicMock(return_value=client)
    monkeypatch.setattr("shared.vision.OpenAI", constructor)

    QwenAdapter(CallOrigin.CARD_GENERATION).complete(
        [], {"type": "object"}, name="answer_card", max_tokens=9, timeout=500
    )
    create = client.chat.completions.create.call_args.kwargs
    assert create["response_format"]["json_schema"]["name"] == "answer_card"
    assert create["max_tokens"] == 9
    assert constructor.call_args.kwargs["timeout"] == 500

    # Existing callers keep the old defaults.
    QwenAdapter(CallOrigin.CARD_GENERATION).complete([], {"type": "object"})
    create = client.chat.completions.create.call_args.kwargs
    assert create["response_format"]["json_schema"]["name"] == "test_v0"
    assert create["max_tokens"] == 2048
    assert constructor.call_args.kwargs["timeout"] == settings.VISION_MODEL_TIMEOUT_SECONDS


# ---------- endpoints and worker ----------


@pytest.fixture
def accounts(db):
    from modules.accounts.models import User

    User.objects.create_user("user@example.com", "demo-user", "password")
    User.objects.create_user("admin@example.com", "demo-admin", "password", role=User.Role.ADMIN)
    User.objects.create_user("admin2@example.com", "other-admin", "password", role=User.Role.ADMIN)


@pytest.fixture
def worker(monkeypatch):
    """Stands in for Celery: queued generations run when `run_all` is called."""
    queued = []
    adapter = FakeAdapter()
    monkeypatch.setattr(
        tasks.compile_answer_card, "apply_async", lambda args, queue: queued.append((args, queue))
    )
    monkeypatch.setattr(tasks, "QwenAdapter", adapter_factory(adapter))

    class Worker:
        def __init__(self):
            self.queued = queued
            self.adapter = adapter

        def run_all(self):
            while queued:
                args, _ = queued.pop(0)
                tasks.compile_answer_card(*args)

    return Worker()


def start(client, markdown=MARKDOWN):
    return client.post(PATH, {"markdown": markdown}, content_type="application/json")


def test_admin_starts_a_generation_and_reads_the_card(accounts, worker):
    admin = login("admin@example.com")[0]
    response = start(admin)
    assert response.status_code == 202
    assert response["Cache-Control"] == "no-store"
    generation = response.json()["data"]
    assert generation["status"] == "running"
    assert generation["card"] is None
    assert worker.queued == [([generation["id"]], "live")]

    running = admin.get(f"{PATH}/{generation['id']}").json()["data"]
    assert running["status"] == "running"

    worker.run_all()
    done = admin.get(f"{PATH}/{generation['id']}")
    assert done.status_code == 200
    body = done.json()["data"]
    assert body["status"] == "succeeded"
    assert body["attempts"] == 1
    assert body["error"] is None
    assert body["finished_at"]
    assert cards.validate_card(body["card"], MARKDOWN) == []
    # The guideline text and the owner never come back from the API.
    assert "markdown" not in body
    assert "owner_id" not in body


def test_markdown_is_dropped_from_the_cache_once_finished(accounts, worker):
    admin = login("admin@example.com")[0]
    generation_id = start(admin).json()["data"]["id"]
    assert "markdown" in answer_cards.load(generation_id)
    worker.run_all()
    assert "markdown" not in answer_cards.load(generation_id)


def test_only_the_admin_who_started_it_can_read_it(accounts, worker):
    admin = login("admin@example.com")[0]
    other = login("admin2@example.com")[0]
    generation_id = start(admin).json()["data"]["id"]
    response = other.get(f"{PATH}/{generation_id}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_regular_users_cannot_generate_or_read(accounts, worker):
    user = login("user@example.com")[0]
    assert start(user).status_code == 403
    admin = login("admin@example.com")[0]
    generation_id = start(admin).json()["data"]["id"]
    assert user.get(f"{PATH}/{generation_id}").status_code == 403


def test_signed_out_requests_are_rejected(accounts, worker):
    from django.test import Client

    assert start(Client()).status_code == 401
    assert worker.queued == []


def test_unknown_or_expired_generation_is_not_found(accounts, worker):
    admin = login("admin@example.com")[0]
    response = admin.get(f"{PATH}/00000000-0000-0000-0000-000000000000")
    assert response.status_code == 404


@pytest.mark.parametrize(
    "markdown", ["", "   \n  ", "x" * 60_001], ids=["empty", "blank", "too_long"]
)
def test_blank_or_too_long_markdown_is_rejected(accounts, worker, markdown):
    admin = login("admin@example.com")[0]
    response = start(admin, markdown)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert worker.queued == []


@pytest.mark.parametrize(
    "replies,code",
    [
        ([ModelUnavailable()], "model_unavailable"),
        ([ModelBudgetExceeded()], "too_long"),
        ([broken_output(), broken_output()], "invalid_card"),
        ([RuntimeError("boom")], "internal"),
    ],
)
def test_failures_end_with_a_safe_error_and_no_card(accounts, worker, replies, code):
    worker.adapter.replies = list(replies)
    admin = login("admin@example.com")[0]
    generation_id = start(admin).json()["data"]["id"]
    worker.run_all()
    body = admin.get(f"{PATH}/{generation_id}").json()["data"]
    assert body["status"] == "failed"
    assert body["card"] is None
    assert body["error"]["code"] == code
    assert body["error"]["message"] == tasks.ERRORS[code]
    if code == "invalid_card":
        assert any("duplicate ids" in p for p in body["error"]["problems"])
    else:
        assert "problems" not in body["error"]


def test_a_duplicate_delivery_does_not_compile_again(accounts, worker):
    admin = login("admin@example.com")[0]
    generation_id = start(admin).json()["data"]["id"]
    worker.run_all()
    assert tasks.compile_answer_card(generation_id) == "succeeded"
    assert len(worker.adapter.calls) == 1


def test_a_generation_that_expired_is_skipped(accounts, worker):
    assert tasks.compile_answer_card("00000000-0000-0000-0000-000000000000") is None
    assert worker.adapter.calls == []
