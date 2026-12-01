"""Save the answer card (card-meta-4 rules) with its guideline version, and test images with it."""

import copy
import io
import json

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from modules.analysis.models import AnalysisRun
from modules.guidelines import cards
from modules.guidelines.models import GuidelineActivation, GuidelineVersion
from modules.submissions.models import Submission
from shared.vision import ModelReply
from tests.analysis_helpers import SUMMARY, SUMMARY_KEY, FakeModel, reply
from tests.card_helpers import KIND, RULE_IDS, SAMPLE_CARD, adapter_factory
from tests.test_answer_cards import MARKDOWN
from tests.test_api_basics import login

VERSIONS = "/api/v1/guidelines/versions"
TESTS = "/api/v1/guidelines/tests"

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def accounts(db):
    from modules.accounts.models import User

    User.objects.create_user("user@example.com", "demo-user", "password")
    User.objects.create_user("admin@example.com", "demo-admin", "password", role=User.Role.ADMIN)


@pytest.fixture
def admin():
    return login("admin@example.com")[0]


@pytest.fixture
def older_card():
    """A hand-made card in the retired card-meta-3 format."""
    return {
        "card_version": "card-meta-3",
        "fields": [
            {
                "id": "daylight",
                "name": "Natural light",
                "applies_to": "every picture",
                "look_for": ["Use natural light.", "Avoid harsh contrast."],
            },
        ],
    }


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


def test_a_card_saves_without_a_guideline_and_every_photo_is_stored_as_null(admin):
    card = copy.deepcopy(SAMPLE_CARD)
    card["rules"][0]["applies_to"] = " Every photo. "
    card["rules"][1]["applies_to"] = f"  {KIND} "
    response = admin.post(
        VERSIONS, {"answer_card": card, "expected_sequence": 0}, content_type="application/json"
    )
    assert response.status_code == 201
    version = response.json()["data"]
    assert version["markdown"] == ""
    assert version["answer_card"] == SAMPLE_CARD
    assert GuidelineVersion.objects.get(pk=version["id"]).answer_card == SAMPLE_CARD


def test_older_cards_stay_readable_and_can_be_reactivated_but_not_saved_new(admin, older_card):
    user = GuidelineVersion._meta.get_field("created_by").related_model.objects.get(
        email="admin@example.com"
    )
    old = GuidelineVersion.objects.create(
        sequence=1,
        markdown="# Old",
        content_hash="h" * 64,
        contract_version="1",
        answer_card=older_card,
        created_by=user,
    )
    assert admin.get(f"{VERSIONS}/{old.pk}").json()["data"]["answer_card"] == older_card
    response = save(admin, card=older_card, expected_sequence=0)
    assert response.status_code == 422
    assert "older card format" in response.json()["error"]["field_errors"][0]["message"]
    assert save(admin, card=SAMPLE_CARD, expected_sequence=0).status_code == 201
    assert admin.post(f"{VERSIONS}/{old.pk}/activate", {"expected_sequence": 2}).status_code == 200


@pytest.mark.parametrize(
    ("patch", "problem"),
    [
        ({"id": "BAD"}, "rules/0/id"),
        ({"id": "daylight\n"}, "rules/0/id"),
        ({"name": " "}, "rules/0/name"),
        ({"name": "x" * 81}, "rules/0/name"),
        ({"applies_to": "people\nplaces"}, "rules/0/applies_to"),
        ({"meets": []}, "rules/0/meets"),
        ({"misses": []}, "rules/0/misses"),
        ({"misses": [" "]}, "rules/0/misses/0"),
        ({"mixed": ["Use daylight.\nAvoid harsh contrast."]}, "rules/0/mixed/0"),
        ({"weight": "low"}, "Additional properties"),
        ({"look_for": ["Use daylight."]}, "Additional properties"),
    ],
)
def test_invalid_rules_do_not_save(admin, patch, problem):
    card = copy.deepcopy(SAMPLE_CARD)
    card["rules"][0].update(patch)
    response = save(admin, markdown="", card=card)
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "INVALID_ANSWER_CARD"
    assert any(problem in field["message"] for field in error["field_errors"])
    assert not GuidelineVersion.objects.exists()


@pytest.mark.parametrize("missing", ["not_a_fault", "mixed", "applies_to"])
def test_every_rule_key_is_required(admin, missing):
    card = copy.deepcopy(SAMPLE_CARD)
    del card["rules"][0][missing]
    assert save(admin, card=card).status_code == 422


def test_rule_ids_are_unique_and_only_admin_can_save(admin):
    user = login("user@example.com")[0]
    assert save(user, markdown="", card=SAMPLE_CARD).status_code == 403
    card = copy.deepcopy(SAMPLE_CARD)
    card["rules"][1]["id"] = card["rules"][0]["id"]
    response = save(admin, markdown="", card=card)
    assert response.status_code == 422
    assert "duplicate rule ids" in response.json()["error"]["field_errors"][0]["message"]


def test_rule_names_must_be_unique_ignoring_case_and_spaces(admin):
    card = copy.deepcopy(SAMPLE_CARD)
    card["rules"][1]["name"] = " " + card["rules"][0]["name"].upper()
    response = save(admin, markdown="", card=card)
    assert response.status_code == 422
    message = response.json()["error"]["field_errors"][0]["message"]
    assert "rule names must be unique" in message and card["rules"][0]["name"] in message
    assert not GuidelineVersion.objects.exists()


def test_saving_without_a_card_always_fails(admin):
    response = save(admin)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_ANSWER_CARD"
    assert GuidelineVersion.objects.count() == 0
    assert not GuidelineActivation.objects.exists()


def test_regular_users_still_cannot_save(admin):
    user = login("user@example.com")[0]
    assert save(user, card=SAMPLE_CARD).status_code == 403


# ---------- image test with the card ----------


class TestModel(FakeModel):
    """The fake model, plus a chat answer for calls that are not rule, kind or summary calls."""

    __test__ = False

    def complete(self, messages, schema, **kwargs):
        if kwargs.get("name") not in ("picture_kinds", "rule_answers", "photo_summary"):
            self.calls.append({"messages": messages, "schema": schema, "key": "chat", **kwargs})
            return ModelReply(
                '{"answer": "The first rule was mixed."}', "fake-qwen", "fake-qwen-returned"
            )
        return super().complete(messages, schema, **kwargs)


@pytest.fixture
def qwen(monkeypatch):
    adapter = TestModel()
    monkeypatch.setattr(
        "modules.analysis.temporary_test_views.QwenAdapter", adapter_factory(adapter)
    )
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


def test_a_rules_only_version_can_be_tested_like_it_is_analyzed(admin, qwen):
    qwen.levels = {RULE_IDS[0]: "misses"}
    assert save(admin, markdown="", card=SAMPLE_CARD).status_code == 201
    response = run_test(admin, markdown="")
    assert response.status_code == 200
    analysis = response.json()["data"]["analysis"]
    assert analysis["provenance"]["guideline"] == "Version 1"
    assert [(a["id"], a["level"]) for a in analysis["result"]["answers"]] == [
        (RULE_IDS[0], "misses"),
        (RULE_IDS[1], "meets"),
        (RULE_IDS[2], "meets"),
    ]
    unsaved = run_test(admin, markdown="   ", card=SAMPLE_CARD)
    assert unsaved.status_code == 200


def test_scoring_entry_points_refuse_an_older_card(admin, older_card, qwen):
    user = GuidelineVersion._meta.get_field("created_by").related_model.objects.get(
        email="admin@example.com"
    )
    old = GuidelineVersion.objects.create(
        sequence=1,
        markdown="# Old",
        content_hash="h" * 64,
        contract_version="1",
        answer_card=older_card,
        created_by=user,
    )
    assert admin.post(f"{VERSIONS}/{old.pk}/activate", {}).status_code == 200
    live = admin.post("/api/v1/submissions", {"file": image_file()})
    assert not Submission.objects.exists()
    batch = admin.post("/api/v1/batches", {"name": "Demo"}).json()["data"]
    batch_url = f"/api/v1/batches/{batch['id']}"
    assert admin.post(f"{batch_url}/uploads", {"file": image_file()}).status_code == 201
    start = admin.post(f"{batch_url}/start", {})
    test = run_test(admin, card=older_card)

    for response in (live, start, test):
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "ANSWER_CARD_OUTDATED"
    assert admin.get(batch_url).json()["data"]["status"] == "draft"
    assert not AnalysisRun.objects.exists()
    assert not qwen.calls


def test_image_test_uses_the_saved_card_and_gives_levels(admin, qwen):
    qwen.levels = {RULE_IDS[0]: "mixed"}
    qwen.kinds = {KIND: "no"}
    assert save(admin, card=SAMPLE_CARD).status_code == 201
    response = run_test(admin)
    assert response.status_code == 200
    analysis = response.json()["data"]["analysis"]
    result = analysis["result"]
    assert result["mode"] == "answer_card"
    assert set(result) == {"mode", "photo_summary", "answers"}  # no score, no mood pairs
    assert result["photo_summary"] == {**SUMMARY, "response_to_user": None}
    assert analysis["provenance"]["guideline"] == "Version 1"
    assert analysis["provenance"]["schema_version"] == cards.CARD_VERSION
    assert [a["id"] for a in result["answers"]] == RULE_IDS
    first, second, _ = result["answers"]
    assert first == {
        "id": RULE_IDS[0],
        "name": "Bright, natural light",
        "applies_to": None,
        "level": "mixed",
        "justification": f"Seen for {RULE_IDS[0]}.",
        "decided_by": "model",
    }
    assert second["level"] == "not_applicable" and second["decided_by"] == "picture_kind_check"
    assert sorted(c["key"] for c in qwen.calls) == sorted(
        ["kinds", *(f"rules:{i}" for i in RULE_IDS), "summary"]
    )


def test_an_image_test_whose_summary_fails_still_gives_the_rule_levels(admin, qwen):
    qwen.queues[SUMMARY_KEY].append(reply("not json"))
    response = run_test(admin, card=SAMPLE_CARD)
    assert response.status_code == 200
    result = response.json()["data"]["analysis"]["result"]
    assert result["photo_summary"] is None
    assert [a["level"] for a in result["answers"]] == ["meets", "meets", "meets"]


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


def test_a_sent_card_equal_to_the_saved_version_is_named_after_it(admin, qwen):
    save(admin, card=SAMPLE_CARD)
    analysis = run_test(admin, card=SAMPLE_CARD).json()["data"]["analysis"]
    assert analysis["provenance"]["guideline"] == "Version 1"
    edited = copy.deepcopy(SAMPLE_CARD)
    edited["rules"][0]["name"] = "Renamed"
    analysis = run_test(admin, card=edited).json()["data"]["analysis"]
    assert analysis["provenance"]["guideline"] == "Unsaved candidate"


def test_a_broken_sent_card_is_refused(admin, qwen):
    card = copy.deepcopy(SAMPLE_CARD)
    card["rules"][0]["meets"] = []
    response = run_test(admin, card=card)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_ANSWER_CARD"
    assert qwen.calls == []


def test_text_without_a_card_is_refused(admin, qwen):
    save(admin, card=SAMPLE_CARD)
    response = run_test(admin, markdown="# Something else\n- Use daylight.")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "NO_ANSWER_CARD"
    assert qwen.calls == []


def test_a_broken_rule_answer_is_a_model_error(admin, qwen):
    save(admin, card=SAMPLE_CARD)
    qwen.card.append(ModelReply("{}", "fake-qwen", "fake-qwen"))
    response = run_test(admin)
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "MODEL_UNAVAILABLE"


def test_chat_works_on_a_card_result(admin, qwen):
    save(admin, card=SAMPLE_CARD)
    preview = run_test(admin).json()["data"]
    response = admin.post(
        f"{TESTS}/messages",
        {
            "context": preview["context"],
            "file": image_file(),
            "messages": json.dumps([{"role": "user", "content": "Why?"}]),
        },
    )
    assert response.status_code == 200
    assert response.json()["data"]["answer"] == "The first rule was mixed."
