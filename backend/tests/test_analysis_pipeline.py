"""The analysis pipeline: claim, prepare, rule calls, checks, save, retries and failure codes."""

import json
import threading
from datetime import timedelta

import pytest
from django.db import close_old_connections
from django.utils import timezone

from modules.analysis import card_analysis, health, pipeline, scheduling
from modules.analysis.contract import FAILURES
from modules.analysis.models import AnalysisAttempt, AnalysisRun
from modules.analysis.services import cancel_queued_run
from modules.guidelines.models import GuidelineVersion
from modules.submissions.models import Submission
from shared import image_prep
from shared.vision import ModelBudgetExceeded, ModelUnavailable
from tests.analysis_helpers import (
    FIRST,
    KIND,
    KINDS,
    RESPONSE,
    RULE_IDS,
    SECOND,
    SUMMARY,
    SUMMARY_KEY,
    FakeModel,
    make_run,
    reply,
)

pytestmark = pytest.mark.django_db
ALL_KEYS = [KINDS, *(f"rules:{i}" for i in RULE_IDS), SUMMARY_KEY]


def fresh(run):
    return AnalysisRun.objects.get(pk=run.pk)


def make_due(run):
    """Move a waiting retry's time into the past, as if the wait had passed."""
    AnalysisRun.objects.filter(pk=run.pk).update(retry_at=timezone.now() - timedelta(seconds=1))


def set_card(run, card):
    """Swap the pinned card under a test run (versions are append-only through the ORM)."""
    GuidelineVersion.objects.filter(pk=run.guideline_version_id).update(answer_card=card)


def attempts(run):
    return list(AnalysisAttempt.objects.filter(analysis_run=run))


# ---------- the happy path ----------


def test_a_valid_run_succeeds_and_saves_everything():
    run, model = make_run(), FakeModel({RULE_IDS[0]: "mixed"})
    assert pipeline.process(run.pk, model) == "succeeded"

    run = fresh(run)
    assert run.status == AnalysisRun.Status.SUCCEEDED
    assert run.started_at and run.finished_at
    assert run.claim_token is None and run.partial_results is None
    result = run.result
    assert result["result_version"] == "result-2" == run.output_schema_version
    assert set(result) == {"result_version", "photo_summary", "answers", "file_facts"}
    assert result["photo_summary"] == {**SUMMARY, "response_to_user": None}
    assert [a["id"] for a in result["answers"]] == RULE_IDS
    assert result["answers"][0] == {
        "id": RULE_IDS[0],
        "name": "Bright, natural light",
        "applies_to": None,
        "level": "mixed",
        "justification": f"Seen for {RULE_IDS[0]}.",
        "decided_by": "model",
    }
    assert result["answers"][1]["applies_to"] == KIND  # read from the card
    assert run.context == ""
    assert result["file_facts"] == {
        "format": "PNG",
        "width": 64,
        "height": 48,
        "megapixels": 0.0,
        "size_bytes": run.submission.image_blob.size_bytes,
        "orientation": None,
        "color_space": None,
        "has_camera_data": False,
        "focal_length_35mm": None,
        "f_number": None,
        "exposure_time_seconds": None,
        "iso": None,
        "flash": None,
    }
    assert run.prompt_template_version == card_analysis.PROMPT_VERSION
    assert len(run.rendered_prompt_hash) == 64
    assert run.model_requested == "fake-model" and run.model_returned == "fake-model-returned"
    assert run.request_params["image_max_side"] == 1024
    assert run.request_params["calls"] == 5 and run.request_params["rules_per_call"] == 1
    assert run.request_params["summary_prompt_version"] == "card-answer-4"
    assert run.request_params["summary_max_tokens"] == 700
    assert run.request_params["picture_kind_check"] is True
    assert run.metadata_used["file"]["width"] == 64
    assert "exif_tags" not in run.metadata_used["file"]  # only whitelisted facts are stored
    assert run.submission.primary_analysis_run_id == run.pk

    (attempt,) = attempts(run)
    assert attempt.outcome == "succeeded" and attempt.error_code == ""
    assert set(attempt.calls) == set(ALL_KEYS)  # jsonb keeps no key order
    assert attempt.calls[FIRST]["status"] == "ok"
    assert attempt.calls[FIRST]["model_request_id"] == f"req-{FIRST}"
    assert attempt.latency_ms is not None and attempt.finished_at
    assert json.loads(attempt.raw_replies[FIRST]["content"])[RULE_IDS[0]]["level"] == "mixed"
    assert json.loads(attempt.raw_replies[KINDS]["content"]) == {KIND: "yes"}
    assert json.loads(attempt.raw_replies[SUMMARY_KEY]["content"]) == SUMMARY


def test_the_summary_is_one_call_with_the_summary_prompt():
    run, model = make_run(), FakeModel()
    assert pipeline.process(run.pk, model) == "succeeded"
    (call,) = model.calls_for(SUMMARY_KEY)
    assert call["name"] == "photo_summary" and call["max_tokens"] == 700
    assert call["messages"][0]["content"] == card_analysis.SUMMARY_SYSTEM
    text = call["messages"][1]["content"][0]["text"]
    assert text == card_analysis.SUMMARY_PROMPT
    assert "at least two feeling words" in text and "neutral: the image is calm" in text
    assert "response_to_user" not in call["schema"]["properties"]


def test_the_summary_answers_the_uploaders_context():
    context = "Does this work for a spring campaign?"
    run, model = make_run(context=context), FakeModel()
    assert pipeline.process(run.pk, model) == "succeeded"
    (call,) = model.calls_for(SUMMARY_KEY)
    assert call["max_tokens"] == 950 and "response_to_user" in call["schema"]["required"]
    text = call["messages"][1]["content"][0]["text"]
    assert context in text and text.endswith(card_analysis.RESPONSE_PROMPT)
    assert fresh(run).result["photo_summary"]["response_to_user"] == RESPONSE


def test_the_summary_never_changes_a_rule_answer():
    """Rule answers come only from the rule calls. Rules named like the summary's parts go by
    the same call ids as its keys, and still get their own calls' answers."""
    run, model = make_run(), FakeModel({"sentiment": "misses", "mood_words": "mixed"})
    card = run.guideline_version.answer_card
    card["rules"][0]["name"] = "Sentiment"
    card["rules"][2]["name"] = "Mood words"
    set_card(run, card)
    assert pipeline.process(run.pk, model) == "succeeded"
    result = fresh(run).result
    assert [(a["id"], a["level"], a["justification"]) for a in result["answers"]] == [
        (RULE_IDS[0], "misses", "Seen for sentiment."),
        (RULE_IDS[1], "meets", f"Seen for {RULE_IDS[1]}."),
        (RULE_IDS[2], "mixed", "Seen for mood_words."),
    ]
    assert result["photo_summary"]["sentiment"] == SUMMARY["sentiment"]


def test_each_rule_gets_its_own_call_with_the_fixed_instruction_and_its_lines():
    run, model = make_run(), FakeModel()
    pipeline.process(run.pk, model)
    assert sorted(c["key"] for c in model.calls) == sorted(ALL_KEYS)
    (call,) = model.calls_for(FIRST)
    assert call["messages"][0]["content"] == card_analysis.SYSTEM
    text = call["messages"][1]["content"][0]["text"]
    assert text.startswith(card_analysis.INSTRUCTION)
    assert text.endswith(
        "[bright_natural_light]\nField: Bright, natural light\nWhat to look for:\n"
        "- Meets: The scene is bright and evenly lit, like daylight.\n"
        "- Misses: Shadows across faces are dark and hard-edged.\n"
        "- Mixed: The light is mostly natural, but a small area has hard shadows.\n"
        "- Not a fault: Soft, gradual shadows that give faces shape are fine."
    )
    assert list(call["schema"]["properties"][RULE_IDS[0]]["properties"]) == [
        "justification",
        "level",
    ]
    # A rule for one kind of photo ends with its own lines too: no in-call applicability
    # question, the picture-kind check alone decides whether it applies.
    (kind_rule,) = model.calls_for(SECOND)
    kind_text = kind_rule["messages"][1]["content"][0]["text"]
    assert kind_text.endswith(
        "[real_unposed_moments]\nField: Real, unposed moments\nWhat to look for:\n"
        "- Meets: People are caught in the middle of a real activity.\n"
        "- Misses: People have stopped what they are doing to pose for the camera.\n"
        "- Misses: Someone staring at a phone screen is the main action of the photo."
    )
    assert all(
        "Applies to" not in t and "Does not apply" not in t and KIND not in t
        for t in (text, kind_text)
    )
    (kinds,) = model.calls_for(KINDS)
    assert kinds["schema"]["properties"] == {KIND: {"enum": ["yes", "no"]}}
    assert f"- {KIND}" in kinds["messages"][1]["content"][0]["text"]


def test_a_rule_whose_kind_the_check_rules_out_is_not_applicable():
    run, model = make_run(), FakeModel({RULE_IDS[1]: "misses"}, kinds={KIND: "no"})
    assert pipeline.process(run.pk, model) == "succeeded"
    second = fresh(run).result["answers"][1]
    assert second["level"] == "not_applicable" and second["justification"] is None
    assert second["decided_by"] == "picture_kind_check"
    assert len(model.calls_for(SECOND)) == 1  # it was asked in parallel, then dropped
    assert fresh(run).result["answers"][0]["decided_by"] == "model"


def test_no_kind_check_when_every_rule_applies_to_every_photo(monkeypatch):
    run, model = make_run(), FakeModel()
    card = run.guideline_version.answer_card
    for rule in card["rules"]:
        rule["applies_to"] = None
    set_card(run, card)
    assert pipeline.process(run.pk, model) == "succeeded"
    assert model.calls_for(KINDS) == []
    assert fresh(run).request_params["picture_kind_check"] is False


@pytest.mark.parametrize(("per_call", "keys"), [(0, 1), (2, 2), (5, 1)])
def test_rules_can_be_grouped_into_fewer_calls_by_a_setting(settings, per_call, keys):
    settings.ANALYSIS_RULES_PER_CALL = per_call
    run, model = make_run(), FakeModel()
    assert pipeline.process(run.pk, model) == "succeeded"
    rule_calls = [c for c in model.calls if c["key"] not in (KINDS, SUMMARY_KEY)]
    assert len(rule_calls) == keys
    assert [a["id"] for a in fresh(run).result["answers"]] == RULE_IDS


def test_every_call_uses_the_worker_timeout_and_the_logprobs_setting(settings):
    settings.VISION_MODEL_WORKER_TIMEOUT_SECONDS = 77
    settings.VISION_MODEL_REQUEST_LOGPROBS = True
    run, model = make_run(), FakeModel()
    pipeline.process(run.pk, model)
    for call in model.calls:
        assert call["timeout"] == 77
        assert call["require_stop"] is False
        image = call["messages"][1]["content"][1]["image_url"]["url"]
        assert image.startswith("data:image/jpeg;base64,")
        assert call["logprobs"] is call["key"].startswith("rules:")


def test_a_rule_call_budget_is_capped_by_the_max_output_tokens_setting(settings):
    run, model = make_run(), FakeModel()
    pipeline.process(run.pk, model)
    assert model.calls_for(FIRST)[0]["max_tokens"] == 900
    assert model.calls_for(KINDS)[0]["max_tokens"] == 140

    settings.VISION_MODEL_MAX_OUTPUT_TOKENS = 700
    run, model = make_run(), FakeModel()
    pipeline.process(run.pk, model)
    assert model.calls_for(FIRST)[0]["max_tokens"] == 700


def test_context_reaches_every_rule_call():
    context = "Is the light bright enough for a spring campaign?"
    run, model = make_run(context=context), FakeModel()
    assert pipeline.process(run.pk, model) == "succeeded"
    for call in model.calls:
        text = call["messages"][1]["content"][0]["text"]
        assert (context in text and "<<<" in text) is (call["key"] != KINDS)
    assert fresh(run).context == context


def test_all_calls_of_a_photo_run_at_once():
    run, model = make_run(), FakeModel()
    barrier = threading.Barrier(len(ALL_KEYS), timeout=5)  # every call must be in flight at once

    def answer(key):
        barrier.wait()
        return model.valid(key)

    for key in ALL_KEYS:
        model.queues[key].append(lambda key=key: answer(key))
    assert pipeline.process(run.pk, model) == "succeeded"


def test_the_model_copy_is_made_once_and_reused_by_retries(monkeypatch):
    run, model = make_run(), FakeModel()
    model.card.append(ModelUnavailable("connection"))
    prepared = []
    original = image_prep.prepare
    monkeypatch.setattr(
        image_prep, "prepare", lambda *a, **k: prepared.append(1) or original(*a, **k)
    )
    pipeline.process(run.pk, model)
    make_due(run)
    assert pipeline.process(run.pk, model) == "succeeded"
    assert len(prepared) == 1
    blob = fresh(run).submission.image_blob
    assert any(name.startswith("model:") for name in blob.derived_keys)


# ---------- the checks ----------


def test_a_broken_reply_fails_the_run_at_once_and_keeps_every_raw_reply():
    run, model = make_run(), FakeModel()
    model.card.append(reply("this is not json"))
    assert pipeline.process(run.pk, model) == "failed"
    run = fresh(run)
    assert run.error_code == "model_output_invalid"
    assert run.result is None and run.submission.primary_analysis_run_id is None
    (attempt,) = attempts(run)  # no automatic repair and no second try
    assert attempt.outcome == "failed" and attempt.error_code == "model_output_invalid"
    assert attempt.raw_replies[FIRST]["content"] == "this is not json"
    assert json.loads(attempt.raw_replies[SECOND]["content"])  # the valid calls are on record
    assert attempt.validation_errors == [f"{FIRST}: model output was not valid JSON"]
    assert len(model.calls) == len(ALL_KEYS)


@pytest.mark.parametrize(
    "content",
    [
        "{}",  # the rule missing
        "[]",
        '{"bright_natural_light": {"x": 1}',  # cut off JSON
    ],
)
def test_replies_that_break_the_schema_are_invalid(content):
    run, model = make_run(), FakeModel()
    model.card.append(reply(content))
    assert pipeline.process(run.pk, model) == "failed"
    assert fresh(run).error_code == "model_output_invalid"


def card_reply_with(mutate):
    data = json.loads(FakeModel().valid_card().content)
    mutate(data)
    return reply(json.dumps(data))


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.pop(RULE_IDS[0]),  # the rule is not answered
        lambda d: d.update(invented={"level": "meets", "justification": "x"}),  # an extra one
        lambda d: d[RULE_IDS[0]].update(level="75"),  # an answer outside the set
        lambda d: d[RULE_IDS[0]].update(justification="x" * 701),  # over-long text
        lambda d: d[RULE_IDS[0]].update(confidence=0.9),  # a key the schema does not know
        lambda d: d.update(overall_verdict="aligned"),
    ],
)
def test_every_rule_must_be_answered_exactly_once_with_allowed_values(mutate):
    run, model = make_run(), FakeModel()
    model.card.append(card_reply_with(mutate))
    assert pipeline.process(run.pk, model) == "failed"
    assert fresh(run).error_code == "model_output_invalid"


def test_a_rule_answered_twice_is_invalid():
    run, model = make_run(), FakeModel()
    good = model.valid_card().content
    first = RULE_IDS[0]
    # Repeat the rule's key: JSON parsers keep the last one, so only a check catches it.
    twice = good.replace(
        f'"{first}"', f'"{first}": {{"justification": "x", "level": "misses"}}, "{first}"', 1
    )
    model.card.append(reply(twice))
    assert pipeline.process(run.pk, model) == "failed"
    run = fresh(run)
    assert run.error_code == "model_output_invalid"
    assert run.result is None


@pytest.mark.parametrize("finish_reason", ["content_filter", "tool_calls", None])
def test_a_reply_that_did_not_stop_normally_is_invalid_even_if_it_parses(finish_reason):
    run, model = make_run(), FakeModel()
    model.card.append(reply(model.valid_card().content, finish_reason=finish_reason))
    assert pipeline.process(run.pk, model) == "failed"
    assert fresh(run).error_code == "model_output_invalid"


def test_the_request_id_of_an_error_answer_is_kept_on_the_attempt():
    run, model = make_run(), FakeModel()
    model.card.append(ModelUnavailable("http", 503, request_id="req-503"))
    assert pipeline.process(run.pk, model) == "queued"
    (attempt,) = attempts(run)
    assert attempt.calls[FIRST]["status"] == "failed"
    assert attempt.calls[FIRST]["model_request_id"] == "req-503"
    assert attempt.calls[SECOND]["model_request_id"] == f"req-{SECOND}"


def test_a_reply_cut_off_at_the_limit_is_too_long_and_cannot_be_retried():
    run, model = make_run(), FakeModel()
    model.card.append(reply('{"bright_natural', finish_reason="length"))
    assert pipeline.process(run.pk, model) == "failed"
    run = fresh(run)
    assert run.error_code == "model_output_too_long"
    (attempt,) = attempts(run)
    assert attempt.raw_replies[FIRST]["content"] == '{"bright_natural'
    assert not FAILURES["model_output_too_long"].can_retry


def test_a_prompt_that_does_not_fit_the_model_is_too_long():
    run, model = make_run(), FakeModel()
    model.card.append(ModelBudgetExceeded())
    assert pipeline.process(run.pk, model) == "failed"
    assert fresh(run).error_code == "model_output_too_long"


def test_strings_are_sanitized_and_a_blank_required_text_is_invalid():
    run, model = make_run(), FakeModel()

    def dirty(data):
        data[RULE_IDS[0]]["justification"] = "  Bright\u200b  window\x00 light.\n\n"

    model.card.append(card_reply_with(dirty))
    assert pipeline.process(run.pk, model) == "succeeded"
    assert fresh(run).result["answers"][0]["justification"] == "Bright window light."

    run, model = make_run(), FakeModel()
    model.card.append(
        card_reply_with(lambda d: d[RULE_IDS[0]].update(justification="\u200b \x00 "))
    )
    assert pipeline.process(run.pk, model) == "failed"
    assert fresh(run).error_code == "model_output_invalid"


def test_a_partial_answer_is_never_saved_as_a_success():
    run, model = make_run(), FakeModel()
    model.other.append(reply("{}"))  # the first rule is fine, the second is not
    assert pipeline.process(run.pk, model) == "failed"
    run = fresh(run)
    assert run.result is None
    assert run.status == AnalysisRun.Status.FAILED
    assert run.submission.primary_analysis_run_id is None


def test_a_broken_reply_wins_over_an_outage_on_another_call():
    run, model = make_run(), FakeModel()
    model.card.append(reply("nope"))
    model.other.append(ModelUnavailable("timeout"))
    assert pipeline.process(run.pk, model) == "failed"  # no retry: the reply was unusable
    assert fresh(run).error_code == "model_output_invalid"


def test_raw_replies_never_reach_the_logs(caplog):
    run, model = make_run(), FakeModel()
    model.card.append(reply("SECRET-RAW-REPLY"))
    caplog.set_level("DEBUG")
    pipeline.process(run.pk, model)
    assert "SECRET-RAW-REPLY" not in caplog.text
    assert fresh(run).attempts.get().raw_replies[FIRST]["content"] == "SECRET-RAW-REPLY"


# ---------- failure codes ----------


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (ModelUnavailable("connection"), "model_unreachable"),
        (ModelUnavailable("timeout"), "model_timeout"),
        (ModelUnavailable("http", 429), "model_busy"),
        (ModelUnavailable("http", 503), "model_busy"),
        (ModelUnavailable("http", 500), "model_error"),
        (ModelUnavailable("http", 502), "model_error"),
    ],
)
def test_outages_are_retried_and_fail_with_their_code_after_the_last_try(error, code, settings):
    settings.ANALYSIS_RETRY_JITTER_SECONDS = 0
    run, model = make_run(), FakeModel()
    for _ in range(6):
        model.card.append(error)
        model.other.append(error)
    assert pipeline.process(run.pk, model) == "queued"
    assert fresh(run).error_code == ""  # not failed yet: it is waiting to retry
    make_due(run)
    assert pipeline.process(run.pk, model) == "queued"
    make_due(run)
    assert pipeline.process(run.pk, model) == "failed"
    run = fresh(run)
    assert run.error_code == code and run.try_number == 3
    assert [(a.attempt_number, a.outcome, a.error_code) for a in attempts(run)] == [
        (1, "retry_scheduled", code),
        (2, "retry_scheduled", code),
        (3, "failed", code),
    ]
    assert FAILURES[code].can_retry


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (ModelUnavailable("http", 400), "internal_error"),
        (ModelUnavailable("http", 401), "internal_error"),
        (ModelUnavailable("not_configured"), "internal_error"),
        (RuntimeError("secret-detail"), "internal_error"),
    ],
)
def test_other_errors_fail_at_once_without_a_retry(error, expected):
    run, model = make_run(), FakeModel()
    model.card.append(error)
    assert pipeline.process(run.pk, model) == "failed"
    run = fresh(run)
    assert run.error_code == expected and len(attempts(run)) == 1
    assert "secret-detail" not in json.dumps(attempts(run)[0].calls)


def test_a_missing_photo_fails_as_image_missing_without_calling_the_model():
    run, model = make_run(store_image=False), FakeModel()
    assert pipeline.process(run.pk, model) == "failed"
    assert fresh(run).error_code == "image_missing"
    assert model.calls == []
    assert not FAILURES["image_missing"].can_retry


def test_a_guideline_without_a_card_fails_safely_as_answer_card_missing():
    run, model = make_run(card=False, markdown="# Old guideline"), FakeModel()
    assert pipeline.process(run.pk, model) == "failed"
    assert fresh(run).error_code == "answer_card_missing"
    assert model.calls == []
    assert not FAILURES["answer_card_missing"].can_retry


def test_a_card_in_an_older_format_fails_as_answer_card_outdated():
    run, model = make_run(), FakeModel()
    set_card(run, {"card_version": "card-meta-3", "fields": []})
    assert pipeline.process(run.pk, model) == "failed"
    assert fresh(run).error_code == "answer_card_outdated"
    assert model.calls == []


def test_every_failure_code_has_a_fixed_safe_message_and_the_agreed_can_retry():
    assert {c: f.can_retry for c, f in FAILURES.items()} == {
        "model_unreachable": True,
        "model_timeout": True,
        "model_busy": True,
        "model_error": True,
        "model_output_invalid": True,
        "model_output_too_long": False,
        "image_missing": False,
        "answer_card_missing": False,
        "answer_card_outdated": False,
        "abandoned": True,
        "internal_error": True,
    }
    assert all(f.message and f.message.endswith(".") for f in FAILURES.values())


# ---------- retries ----------


def test_a_retry_waits_ten_then_thirty_seconds_plus_jitter(settings):
    settings.ANALYSIS_RETRY_JITTER_SECONDS = 3
    run, model = make_run(), FakeModel()
    for _ in range(4):
        model.card.append(ModelUnavailable("timeout"))
    pipeline.process(run.pk, model)
    waited = (fresh(run).retry_at - timezone.now()).total_seconds()
    assert 9 < waited <= 13.5
    make_due(run)
    pipeline.process(run.pk, model)
    waited = (fresh(run).retry_at - timezone.now()).total_seconds()
    assert 29 < waited <= 33.5


def test_retry_waits_come_from_settings_and_the_last_one_repeats(settings):
    settings.ANALYSIS_RETRY_WAITS_SECONDS = [5.0]
    settings.ANALYSIS_RETRY_JITTER_SECONDS = 0
    assert pipeline.retry_wait_seconds(1) == 5 and pipeline.retry_wait_seconds(2) == 5
    settings.ANALYSIS_RETRY_WAITS_SECONDS = [1.0, 2.0, 3.0]
    assert [pipeline.retry_wait_seconds(n) for n in (1, 2, 3, 4, 9)] == [1, 2, 3, 3, 3]


def test_the_number_of_tries_is_a_setting(settings):
    settings.ANALYSIS_MAX_TRIES = 1
    run, model = make_run(), FakeModel()
    model.card.append(ModelUnavailable("connection"))
    assert pipeline.process(run.pk, model) == "failed"
    assert fresh(run).error_code == "model_unreachable"


def test_a_waiting_retry_cannot_be_claimed_before_its_time():
    run, model = make_run(), FakeModel()
    model.card.append(ModelUnavailable("connection"))
    pipeline.process(run.pk, model)
    waiting = fresh(run)
    assert waiting.status == "queued" and waiting.retry_at > timezone.now()
    assert waiting.sent_to_queue_at is None  # the scheduler sends it when it is due
    # A stale duplicate queue message must not skip the wait.
    assert pipeline.process(run.pk, model) == "queued"
    assert len(attempts(run)) == 1
    assert pipeline.claim_run(run.pk) is None
    make_due(run)
    assert pipeline.process(run.pk, model) == "succeeded"


def test_only_the_failed_call_is_redone_when_the_others_already_succeeded():
    run, model = make_run(), FakeModel()
    model.other.append(ModelUnavailable("http", 503))
    assert pipeline.process(run.pk, model) == "queued"
    waiting = fresh(run)
    assert set(waiting.partial_results["calls"]) == set(ALL_KEYS) - {SECOND}

    make_due(run)
    assert pipeline.process(run.pk, model) == "succeeded"
    assert len(model.calls_for(FIRST)) == 1  # the valid calls were kept
    assert len(model.calls_for(KINDS)) == 1
    assert len(model.calls_for(SECOND)) == 2
    run = fresh(run)
    assert run.partial_results is None and len(run.result["answers"]) == len(RULE_IDS)
    second = attempts(run)[1]
    assert second.calls[FIRST]["status"] == "reused"
    assert second.calls[SECOND]["status"] == "ok"
    assert FIRST not in second.raw_replies  # nothing new came back for a reused call


def test_kept_calls_from_an_older_prompt_are_not_reused(monkeypatch):
    run, model = make_run(), FakeModel()
    model.other.append(ModelUnavailable("timeout"))
    pipeline.process(run.pk, model)
    monkeypatch.setattr(card_analysis, "PROMPT_VERSION", "rule-levels-next")
    make_due(run)
    assert pipeline.process(run.pk, model) == "succeeded"
    assert len(model.calls_for(FIRST)) == 2


def test_a_kept_summary_from_an_older_summary_prompt_is_not_reused(monkeypatch):
    run, model = make_run(), FakeModel()
    model.other.append(ModelUnavailable("timeout"))
    pipeline.process(run.pk, model)
    monkeypatch.setattr(card_analysis, "SUMMARY_PROMPT_VERSION", "card-answer-next")
    make_due(run)
    assert pipeline.process(run.pk, model) == "succeeded"
    assert len(model.calls_for(SUMMARY_KEY)) == 2
    assert len(model.calls_for(FIRST)) == 1  # the rule calls' prompt did not change


# ---------- claims, duplicates and cancel ----------


def test_a_duplicate_delivery_does_nothing():
    run, model = make_run(), FakeModel()
    assert pipeline.process(run.pk, model) == "succeeded"
    calls = len(model.calls)
    assert pipeline.process(run.pk, model) == "succeeded"
    assert len(model.calls) == calls
    assert len(attempts(run)) == 1


def test_a_run_another_worker_holds_is_skipped():
    run = make_run()
    claim = pipeline.claim_run(run.pk)
    assert claim is not None
    model = FakeModel()
    assert pipeline.process(run.pk, model) == "processing"
    assert model.calls == []


def test_a_missing_run_is_ignored():
    assert pipeline.process("00000000-0000-4000-8000-000000000000", FakeModel()) == "missing"


@pytest.mark.django_db(transaction=True)
def test_only_one_of_many_simultaneous_claims_wins():
    run = make_run()
    barrier = threading.Barrier(6, timeout=10)
    results = []

    def attempt():
        close_old_connections()
        try:
            barrier.wait()
            results.append(pipeline.claim_run(run.pk))
        finally:
            close_old_connections()

    threads = [threading.Thread(target=attempt) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    winners = [r for r in results if r is not None]
    assert len(winners) == 1 and len(results) == 6
    run = fresh(run)
    assert run.status == "processing" and run.try_number == 1
    assert run.claim_token == winners[0].token
    assert len(attempts(run)) == 1


def test_a_claim_records_its_token_expiry_and_try_number(settings):
    settings.ANALYSIS_CLAIM_TTL_SECONDS = 270
    run = make_run()
    claim = pipeline.claim_run(run.pk)
    run = fresh(run)
    assert run.claim_token == claim.token and run.try_number == 1 and claim.attempt_number == 1
    left = (run.claim_expires_at - timezone.now()).total_seconds()
    assert 265 < left <= 270
    assert run.started_at is not None
    assert attempts(run)[0].outcome == "running"


def test_cancel_stops_queued_and_waiting_runs_at_once_but_not_a_running_one():
    queued, model = make_run(), FakeModel()
    assert cancel_queued_run(queued.pk) is True
    assert pipeline.process(queued.pk, model) == "cancelled"  # a message still in Redis is skipped
    assert model.calls == []

    waiting = make_run()
    model.card.append(ModelUnavailable("timeout"))
    pipeline.process(waiting.pk, model)
    assert fresh(waiting).retry_at is not None
    assert cancel_queued_run(waiting.pk) is True
    assert fresh(waiting).status == "cancelled" and fresh(waiting).retry_at is None

    running = make_run()
    pipeline.claim_run(running.pk)
    assert cancel_queued_run(running.pk) is False
    assert fresh(running).status == "processing"  # running ones finish


# ---------- expired claims and late saves ----------


def expire(run):
    AnalysisRun.objects.filter(pk=run.pk).update(
        claim_expires_at=timezone.now() - timedelta(seconds=1)
    )


def test_a_late_save_by_the_old_claim_holder_is_rejected():
    run, model = make_run(), FakeModel()
    old = pipeline.claim_run(run.pk)  # worker A claims, then hangs
    expire(run)
    scheduling.recover_expired_claims()  # the scheduler recovers the run
    assert fresh(run).status == "queued"
    assert [a.outcome for a in attempts(run)] == ["abandoned"]

    assert pipeline.process(run.pk, model) == "succeeded"  # worker B finishes it
    result = fresh(run).result

    late = pipeline.run_try(fresh(run), FakeModel({i: "misses" for i in RULE_IDS}))  # A wakes up
    assert pipeline.save_outcome(old, late) == "claim_lost"
    run = fresh(run)
    assert run.result == result and run.status == "succeeded"
    assert [a.outcome for a in attempts(run)] == ["abandoned", "succeeded"]  # one result only


def test_a_late_save_cannot_overwrite_a_failure_or_a_requeued_run():
    run = make_run()
    old = pipeline.claim_run(run.pk)
    expire(run)
    scheduling.recover_expired_claims()
    late = pipeline.run_try(fresh(run), FakeModel())
    assert pipeline.save_outcome(old, late) == "claim_lost"  # requeued: the token is gone
    run = fresh(run)
    assert run.status == "queued" and run.result is None
    assert run.submission.primary_analysis_run_id is None


# ---------- model health ----------


def test_outage_failures_in_a_row_mark_the_model_down_and_any_answer_clears_it(settings):
    settings.MODEL_DOWN_FAILURE_THRESHOLD = 3
    for _ in range(2):
        health.record_try(answered=False, outage_failed=True)
    assert not health.is_down()
    health.record_try(answered=False, outage_failed=False)  # not an outage: no change
    health.record_try(answered=False, outage_failed=True)
    assert health.is_down()
    health.record_try(answered=True, outage_failed=False)
    assert not health.is_down()


def test_a_busy_model_is_not_an_outage(settings):
    settings.MODEL_DOWN_FAILURE_THRESHOLD = 1
    run, model = make_run(), FakeModel()
    model.card.append(ModelUnavailable("http", 429))
    model.other.append(ModelUnavailable("http", 429))
    pipeline.process(run.pk, model)
    assert not health.is_down()


def test_worker_outcomes_feed_the_health_state(settings):
    settings.MODEL_DOWN_FAILURE_THRESHOLD = 2
    for _ in range(2):
        run, model = make_run(), FakeModel()
        for key in ALL_KEYS:
            model.queues[key].append(ModelUnavailable("connection"))
        pipeline.process(run.pk, model)
    assert health.is_down()


def test_a_batch_photo_waits_without_a_try_while_the_model_is_down():
    run, model = make_run(Submission.Source.BATCH), FakeModel()
    AnalysisRun.objects.filter(pk=run.pk).update(sent_to_queue_at=timezone.now())
    for _ in range(5):
        health.record_try(answered=False, outage_failed=True)
    assert pipeline.process(run.pk, model) == "paused"
    run = fresh(run)
    assert run.status == "queued" and run.try_number == 0
    assert run.sent_to_queue_at is None and attempts(run) == []
    assert model.calls == []


def test_a_live_photo_still_tries_while_the_model_is_down():
    run, model = make_run(Submission.Source.LIVE), FakeModel()
    for _ in range(5):
        health.record_try(answered=False, outage_failed=True)
    assert pipeline.process(run.pk, model) == "succeeded"
    assert not health.is_down()  # the answer shows the model is back


def test_file_facts_turn_the_flash_code_into_a_name_and_keep_absent_facts_null():
    base = {"format": "JPEG", "width": 10, "height": 5, "megapixels": 0.0}
    quiet = pipeline.file_facts({**base, "flash_code": 16.0, "iso": 400.0}, 99)
    assert quiet["flash"] == "did_not_fire" and quiet["iso"] == 400
    assert pipeline.file_facts({**base, "flash_code": 1.0}, 99)["flash"] == "fired"
    assert pipeline.file_facts(base, 99)["flash"] is None
    assert pipeline.file_facts(base, 99)["size_bytes"] == 99
