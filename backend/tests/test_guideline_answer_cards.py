"""Backlog 9.2: save the answer card with its guideline version, and test images with it."""

import copy
import io
import json
import math

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from modules.analysis import card_analysis
from modules.guidelines import cards
from modules.guidelines.models import GuidelineVersion
from shared.vision import ModelReply, ModelUnavailable
from tests.test_answer_cards import MARKDOWN, SAMPLE_CARD
from tests.test_stub_api import login

VERSIONS = "/api/v1/guidelines/versions"
TESTS = "/api/v1/guidelines/tests"
FIELD_IDS = [f["id"] for f in SAMPLE_CARD["fields"]]
MOOD_IDS = [a["id"] for a in SAMPLE_CARD["mood_axes"]]
SUMMARY = {
    "content_description": "A person reads by a sunny window.",
    "vibe_and_mood": "Calm and bright.",
    "sentiment": {"label": "positive", "analysis": "Warm daylight and a relaxed pose."},
    "mood_words": ["calm", "bright", "warm"],
}

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def accounts(db):
    from modules.accounts.models import User

    User.objects.create_user("user@example.com", "demo-user", "password")
    User.objects.create_user("admin@example.com", "demo-admin", "password", role=User.Role.ADMIN)


@pytest.fixture
def admin():
    return login("admin@example.com")[0]


def save(client, markdown=MARKDOWN, card=None, expected_sequence=0):
    body = {"markdown": markdown, "expected_sequence": expected_sequence}
    if card is not None:
        body["answer_card"] = card
    return client.post(VERSIONS, body, content_type="application/json")


# ---------- saving the card ----------


def test_card_is_saved_with_the_version_and_read_back(admin):
    response = save(admin, card=SAMPLE_CARD)
    assert response.status_code == 201
    assert response.json()["data"]["answer_card"] == SAMPLE_CARD
    version_id = response.json()["data"]["id"]
    assert admin.get(f"{VERSIONS}/{version_id}").json()["data"]["answer_card"] == SAMPLE_CARD
    assert admin.get("/api/v1/guidelines/active").json()["data"]["answer_card"] == SAMPLE_CARD


def test_admin_edits_to_the_card_are_kept(admin):
    edited = copy.deepcopy(SAMPLE_CARD)
    edited["fields"][0]["weight"] = "low"
    edited["fields"][0]["must_pass"] = False
    del edited["fields"][1]  # the admin removed a criterion
    response = save(admin, card=edited)
    assert response.status_code == 201
    saved = response.json()["data"]["answer_card"]
    assert saved["fields"][0]["weight"] == "low"
    assert saved["fields"][0]["must_pass"] is False
    assert len(saved["fields"]) == len(SAMPLE_CARD["fields"]) - 1


def test_saving_without_a_card_still_works_while_it_is_optional(admin):
    response = save(admin)
    assert response.status_code == 201
    assert response.json()["data"]["answer_card"] is None


def test_saving_without_a_card_fails_once_required(admin, settings):
    settings.GUIDELINE_REQUIRE_ANSWER_CARD = True
    response = save(admin)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_ANSWER_CARD"
    assert GuidelineVersion.objects.count() == 0


def test_a_card_from_other_text_is_refused(admin):
    response = save(admin, markdown=MARKDOWN + "\n- One more rule.", card=SAMPLE_CARD)
    assert response.status_code == 422
    body = response.json()["error"]
    assert body["code"] == "INVALID_ANSWER_CARD"
    assert any("guideline_hash mismatch" in e["message"] for e in body["field_errors"])
    assert GuidelineVersion.objects.count() == 0


@pytest.mark.parametrize(
    "breakage",
    ["duplicate_ids", "bad_weight", "missing_anchor", "summary_removed_is_restored"],
)
def test_broken_cards_are_refused(admin, breakage):
    card = copy.deepcopy(SAMPLE_CARD)
    if breakage == "duplicate_ids":
        card["fields"][1]["id"] = card["fields"][0]["id"]
    elif breakage == "bad_weight":
        card["fields"][0]["weight"] = "critical"
    elif breakage == "missing_anchor":
        del card["fields"][0]["anchors"]["50"]
    else:
        # The locked summary block is put back by code, so dropping it is not an error.
        del card["photo_summary"]
        assert save(admin, card=card).status_code == 201
        return
    response = save(admin, card=card)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_ANSWER_CARD"
    assert GuidelineVersion.objects.count() == 0


def test_regular_users_still_cannot_save(admin):
    user = login("user@example.com")[0]
    assert save(user, card=SAMPLE_CARD).status_code == 403


# ---------- confidence from token probabilities ----------


def tokens_for(scores, probability=0.8, runner_up="50"):
    """A fake model reply split into tokens, with logprobs on each score token."""
    pieces = ['{"fields":{']
    for i, (field_id, score) in enumerate(scores.items()):
        pieces.append(("," if i else "") + f'"{field_id}":{{"score":"')
        pieces.append(("score", score))
        pieces.append('","evidence":"Seen in the photo."}')
    mood = ",".join(f'"{m}":"present"' for m in MOOD_IDS)
    pieces.append('},"mood":{' + mood + "}}")
    tokens = []
    for piece in pieces:
        if isinstance(piece, tuple):
            score = piece[1]
            other = runner_up if score != runner_up else "25"
            tokens.append(
                {
                    "token": score,
                    "logprob": math.log(probability),
                    "top": [
                        {"token": score, "logprob": math.log(probability)},
                        {"token": other, "logprob": math.log(1 - probability)},
                    ],
                }
            )
        else:
            tokens.append({"token": piece, "logprob": 0.0, "top": []})
    return "".join(t["token"] for t in tokens), tokens


def test_score_probability_is_read_from_the_score_token():
    text, tokens = tokens_for({"light": "75", "focus": "100"})
    first = card_analysis.score_probabilities(tokens, '"light"', cards.SCORE5_ANSWERS)
    assert first["answer"] == "75"
    assert first["probability"] == pytest.approx(0.8, abs=0.001)
    assert first["distribution"]["50"] == pytest.approx(0.2, abs=0.001)
    second = card_analysis.score_probabilities(tokens, '"focus"', cards.SCORE5_ANSWERS)
    assert second["answer"] == "100"
    assert json.loads(text)["fields"]["focus"]["score"] == "100"


def test_no_tokens_means_no_confidence():
    assert card_analysis.score_probabilities(None, '"light"', cards.SCORE5_ANSWERS) is None


# ---------- image test with the card ----------


class CardAdapter:
    """Fake Qwen for the image test: a card answer, then a photo summary."""

    def __init__(self, scores=None, summary=SUMMARY):
        self.scores = scores or {i: "100" for i in FIELD_IDS}
        self.summary = summary
        self.calls = []

    def complete(self, messages, schema, **kwargs):
        self.calls.append({"messages": messages, "schema": schema, **kwargs})
        if kwargs.get("name") == "full_card":
            text, tokens = tokens_for(self.scores)
            return ModelReply(text, "fake-qwen", "fake-qwen-returned", tokens)
        if kwargs.get("name") == "photo_summary":
            if isinstance(self.summary, Exception):
                raise self.summary
            return ModelReply(json.dumps(self.summary), "fake-qwen", "fake-qwen-returned")
        # Anything else is the provisional test-v0 call.
        return ModelReply(
            json.dumps(
                {
                    "schema_version": "test-v0",
                    "summary": "Fine.",
                    "characteristics": [
                        {
                            "name": "Lighting",
                            "status": "pass",
                            "explanation": "Bright.",
                            "evidence": ["Daylight"],
                            "uncertainty_reason": None,
                        }
                    ],
                }
            ),
            "fake-qwen",
            "fake-qwen-returned",
        )


@pytest.fixture
def qwen(monkeypatch):
    adapter = CardAdapter()
    monkeypatch.setattr("modules.analysis.temporary_test_views.QwenAdapter", lambda: adapter)
    return adapter


def image_file():
    output = io.BytesIO()
    Image.new("RGB", (20, 10), "white").save(output, format="PNG")
    return SimpleUploadedFile("photo.png", output.getvalue(), "image/png")


def run_test(client, markdown=MARKDOWN, card=None):
    body = {"markdown": markdown, "file": image_file()}
    if card is not None:
        body["answer_card"] = json.dumps(card)
    return client.post(TESTS, body)


def test_image_test_uses_the_saved_card_and_shows_confidence(admin, qwen):
    qwen.scores = {i: "100" for i in FIELD_IDS} | {FIELD_IDS[0]: "25"}
    assert save(admin, card=SAMPLE_CARD).status_code == 201
    response = run_test(admin)
    assert response.status_code == 200
    analysis = response.json()["data"]["analysis"]
    result = analysis["result"]
    assert result["mode"] == "answer_card"
    assert analysis["computed_verdict"] is None  # no overall verdict
    assert analysis["provenance"]["guideline"] == "Version 1"
    assert analysis["provenance"]["schema_version"] == cards.CARD_VERSION
    assert [a["id"] for a in result["answers"]] == FIELD_IDS
    first = result["answers"][0]
    assert first["answer"] == "25"
    assert first["score"] == 25
    assert first["confidence"] == pytest.approx(0.8, abs=0.001)
    assert first["weight"] == SAMPLE_CARD["fields"][0]["weight"]
    assert first["must_pass"] == SAMPLE_CARD["fields"][0]["must_pass"]
    assert first["evidence"] == "Seen in the photo."
    assert result["photo_summary"] == SUMMARY
    assert {m["answer"] for m in result["mood"]} == {"present"}
    assert qwen.calls[0]["logprobs"] is True


def test_image_test_writes_nothing(admin, qwen):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    save(admin, card=SAMPLE_CARD)
    with CaptureQueriesContext(connection) as queries:
        assert run_test(admin).status_code == 200
    writes = [q["sql"] for q in queries if q["sql"].split()[0] in {"INSERT", "UPDATE", "DELETE"}]
    assert writes == []


def test_a_card_sent_with_the_test_is_used(admin, qwen):
    response = run_test(admin, card=SAMPLE_CARD)
    assert response.status_code == 200
    analysis = response.json()["data"]["analysis"]
    assert analysis["result"]["mode"] == "answer_card"
    assert analysis["provenance"]["guideline"] == "Unsaved candidate"


def test_a_sent_card_for_other_text_is_refused(admin, qwen):
    response = run_test(admin, markdown=MARKDOWN + "\n- Changed.", card=SAMPLE_CARD)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_ANSWER_CARD"
    assert qwen.calls == []


def test_text_without_a_card_falls_back_to_the_provisional_preview(admin, qwen):
    save(admin, card=SAMPLE_CARD)
    response = run_test(admin, markdown="# Something else\n- Use daylight.")
    assert response.status_code == 200
    analysis = response.json()["data"]["analysis"]
    assert "mode" not in analysis["result"]
    assert analysis["provenance"]["schema_version"] == "test-v0"


def test_a_failed_summary_keeps_the_criteria(admin, qwen):
    qwen.summary = ModelUnavailable()
    save(admin, card=SAMPLE_CARD)
    response = run_test(admin)
    assert response.status_code == 200
    result = response.json()["data"]["analysis"]["result"]
    assert result["photo_summary"] is None
    assert len(result["answers"]) == len(FIELD_IDS)


def test_a_broken_card_answer_is_a_model_error(admin, qwen, monkeypatch):
    save(admin, card=SAMPLE_CARD)

    def broken(messages, schema, **kwargs):
        return ModelReply('{"fields": {}}', "fake-qwen", "fake-qwen")

    monkeypatch.setattr(qwen, "complete", broken)
    response = run_test(admin)
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "MODEL_UNAVAILABLE"


def test_chat_works_on_a_card_result(admin, qwen, monkeypatch):
    save(admin, card=SAMPLE_CARD)
    preview = run_test(admin).json()["data"]

    def chat_reply(messages, schema, **kwargs):
        return ModelReply('{"answer": "The first criterion scored lower."}', "q", "q")

    monkeypatch.setattr(qwen, "complete", chat_reply)
    response = admin.post(
        f"{TESTS}/messages",
        {
            "context": preview["context"],
            "file": image_file(),
            "messages": json.dumps([{"role": "user", "content": "Why?"}]),
        },
    )
    assert response.status_code == 200
    assert response.json()["data"]["answer"] == "The first criterion scored lower."
