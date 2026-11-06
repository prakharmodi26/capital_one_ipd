"""The analysis pipeline: claim, prepare, two calls, checks, save, retries and failure codes."""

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
from modules.guidelines import cards
from modules.submissions.models import Submission
from shared import image_prep
from shared.vision import ModelBudgetExceeded, ModelUnavailable
from tests.analysis_helpers import (
    FIELD_IDS,
    MOOD_IDS,
    RESPONSE,
    SAMPLE_CARD,
    FakeModel,
    make_run,
    reply,
)

pytestmark = pytest.mark.django_db


def fresh(run):
    return AnalysisRun.objects.get(pk=run.pk)


def make_due(run):
    """Move a waiting retry's time into the past, as if the wait had passed."""
    AnalysisRun.objects.filter(pk=run.pk).update(retry_at=timezone.now() - timedelta(seconds=1))


def attempts(run):
    return list(AnalysisAttempt.objects.filter(analysis_run=run))


# ---------- the happy path ----------


def test_a_valid_run_succeeds_and_saves_everything():
    run, model = make_run(), FakeModel({i: "75" for i in FIELD_IDS})
    assert pipeline.process(run.pk, model) == "succeeded"

    run = fresh(run)
    assert run.status == AnalysisRun.Status.SUCCEEDED
    assert run.started_at and run.finished_at
    assert run.claim_token is None and run.partial_results is None
    result = run.result
    assert result["result_version"] == "result-1" == run.output_schema_version
    assert set(result) == {"result_version", "photo_summary", "answers", "mood", "file_facts"}
    assert run.guideline_version.answer_card["guideline_hash"] == cards.guideline_hash(
        "# Photos\n- Use daylight."
    )
    assert [a["id"] for a in result["answers"]] == FIELD_IDS
    assert [m["id"] for m in result["mood"]] == MOOD_IDS
    first = result["answers"][0]
    assert first["answer"] == "75" and first["score"] == 75
    assert first["confidence"] == pytest.approx(0.8, abs=0.001)
    assert first["score_probabilities"]["75"] == pytest.approx(0.8, abs=0.001)
    assert first["weight"] == SAMPLE_CARD["fields"][0]["weight"]  # read from the card
    assert result["photo_summary"]["content_description"]
    assert result["photo_summary"]["response_to_user"] is None  # no context, no reply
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
    assert run.metadata_used["file"]["width"] == 64
    assert "exif_tags" not in run.metadata_used["file"]  # only whitelisted facts are stored
    assert run.submission.primary_analysis_run_id == run.pk

    (attempt,) = attempts(run)
    assert attempt.outcome == "succeeded" and attempt.error_code == ""
    assert attempt.calls["card"]["status"] == "ok"
    assert attempt.calls["card"]["model_request_id"] == "req-card"
    assert attempt.calls["summary"]["model_request_id"] == "req-summary"
    assert attempt.latency_ms is not None and attempt.finished_at
    assert json.loads(attempt.raw_card_reply)["fields"]
    assert json.loads(attempt.raw_summary_reply)["mood_words"]


def test_both_calls_use_the_worker_timeout_and_the_logprobs_setting(settings):
    settings.VISION_MODEL_WORKER_TIMEOUT_SECONDS = 77
    settings.VISION_MODEL_REQUEST_LOGPROBS = False
    run, model = make_run(), FakeModel()
    pipeline.process(run.pk, model)
    assert {c["name"] for c in model.calls} == {"full_card", "photo_summary"}
    for call in model.calls:
        assert call["timeout"] == 77
        assert call["require_stop"] is False
        image = call["messages"][1]["content"][1]["image_url"]["url"]
        assert image.startswith("data:image/jpeg;base64,")
    assert model.calls_named("full_card")[0]["logprobs"] is False


def test_the_card_budget_is_capped_by_the_max_output_tokens_setting(settings):
    run, model = make_run(), FakeModel()
    pipeline.process(run.pk, model)
    expected = 500 + 200 * len(FIELD_IDS)
    assert model.calls_named("full_card")[0]["max_tokens"] == expected
    assert model.calls_named("photo_summary")[0]["max_tokens"] == 700

    settings.VISION_MODEL_MAX_OUTPUT_TOKENS = 1000
    run, model = make_run(), FakeModel()
    pipeline.process(run.pk, model)
    assert model.calls_named("full_card")[0]["max_tokens"] == 1000


def test_context_reaches_both_calls_and_the_summary_answers_it():
    context = "Is the light bright enough for a spring campaign?"
    run, model = make_run(context=context), FakeModel()
    assert pipeline.process(run.pk, model) == "succeeded"
    for call in model.calls:
        text = call["messages"][1]["content"][0]["text"]
        assert context in text and "<<<" in text
    summary_call = model.calls_named("photo_summary")[0]
    assert "response_to_user" in summary_call["schema"]["required"]
    assert "Never say whether the photo passes" in summary_call["messages"][1]["content"][0]["text"]
    assert summary_call["max_tokens"] == 950
    run = fresh(run)
    assert run.result["photo_summary"]["response_to_user"] == RESPONSE
    assert run.context == context


def test_without_context_the_summary_call_has_no_response_field():
    run, model = make_run(), FakeModel()
    pipeline.process(run.pk, model)
    summary_call = model.calls_named("photo_summary")[0]
    assert "response_to_user" not in summary_call["schema"]["properties"]
    assert "<<<" not in summary_call["messages"][1]["content"][0]["text"]


def test_the_two_calls_run_in_parallel():
    run, model = make_run(), FakeModel()
    barrier = threading.Barrier(2, timeout=5)  # both calls must be in flight at once

    def card():
        barrier.wait()
        return model.valid_card()

    def summary():
        barrier.wait()
        return model.valid_summary()

    model.card.append(card)
    model.summary.append(summary)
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


def test_a_broken_card_reply_fails_the_run_at_once_and_keeps_both_raw_replies():
    run, model = make_run(), FakeModel()
    model.card.append(reply("this is not json"))
    assert pipeline.process(run.pk, model) == "failed"
    run = fresh(run)
    assert run.error_code == "model_output_invalid"
    assert run.result is None and run.submission.primary_analysis_run_id is None
    (attempt,) = attempts(run)  # no automatic repair and no second try
    assert attempt.outcome == "failed" and attempt.error_code == "model_output_invalid"
    assert attempt.raw_card_reply == "this is not json"
    assert json.loads(attempt.raw_summary_reply)["mood_words"]  # the valid half is on record too
    assert attempt.validation_errors == ["card: model output was not valid JSON"]
    assert len(model.calls) == 2


@pytest.mark.parametrize(
    "content",
    [
        '{"fields": {}, "mood": {}}',  # criteria missing
        "[]",
        '{"fields": {"x": 1}',  # cut off JSON
    ],
)
def test_replies_that_break_the_schema_are_invalid(content):
    run, model = make_run(), FakeModel()
    model.card.append(reply(content))
    assert pipeline.process(run.pk, model) == "failed"
    assert fresh(run).error_code == "model_output_invalid"


def card_reply_with(mutate):
    model = FakeModel()
    data = json.loads(model.valid_card().content)
    mutate(data)
    return reply(json.dumps(data))


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d["fields"].pop(FIELD_IDS[0]),  # a criterion is not answered
        lambda d: d["fields"].update(invented={"score": "100", "evidence": "x"}),  # an extra one
        lambda d: d["fields"][FIELD_IDS[0]].update(score="60"),  # an answer outside the set
        lambda d: d["fields"][FIELD_IDS[0]].update(evidence="x" * 601),  # over-long text
        lambda d: d["mood"].update(authentic_vs_artificial="maybe"),
        lambda d: d.update(overall_verdict="aligned"),  # a field the schema does not know
    ],
)
def test_every_criterion_must_be_answered_exactly_once_with_allowed_values(mutate):
    run, model = make_run(), FakeModel()
    model.card.append(card_reply_with(mutate))
    assert pipeline.process(run.pk, model) == "failed"
    assert fresh(run).error_code == "model_output_invalid"


def test_a_criterion_answered_twice_is_invalid():
    run, model = make_run(), FakeModel()
    good = model.valid_card().content
    first = FIELD_IDS[0]
    # Repeat the first criterion's key: JSON parsers keep the last one, so only a check catches it.
    twice = good.replace(f'"{first}"', f'"{first}":{{"score":"0","evidence":"first"}},"{first}"', 1)
    model.card.append(reply(twice))
    assert pipeline.process(run.pk, model) == "failed"
    run = fresh(run)
    assert run.error_code == "model_output_invalid"
    assert run.result is None


@pytest.mark.parametrize("finish_reason", ["content_filter", "tool_calls", None])
def test_a_reply_that_did_not_stop_normally_is_invalid_even_if_it_parses(finish_reason):
    run, model = make_run(), FakeModel()
    good = model.valid_card()
    model.card.append(reply(good.content, finish_reason=finish_reason, tokens=good.logprob_tokens))
    assert pipeline.process(run.pk, model) == "failed"
    assert fresh(run).error_code == "model_output_invalid"


def test_the_request_id_of_an_error_answer_is_kept_on_the_attempt():
    run, model = make_run(), FakeModel()
    model.card.append(ModelUnavailable("http", 503, request_id="req-503"))
    assert pipeline.process(run.pk, model) == "queued"
    (attempt,) = attempts(run)
    assert attempt.calls["card"]["status"] == "failed"
    assert attempt.calls["card"]["model_request_id"] == "req-503"
    assert attempt.calls["summary"]["model_request_id"] == "req-summary"


def test_a_reply_cut_off_at_the_limit_is_too_long_and_cannot_be_retried():
    run, model = make_run(), FakeModel()
    model.card.append(reply('{"fields": {"real_and', finish_reason="length"))
    assert pipeline.process(run.pk, model) == "failed"
    run = fresh(run)
    assert run.error_code == "model_output_too_long"
    (attempt,) = attempts(run)
    assert attempt.raw_card_reply == '{"fields": {"real_and'
    assert not FAILURES["model_output_too_long"].can_retry


def test_a_prompt_that_does_not_fit_the_model_is_too_long():
    run, model = make_run(), FakeModel()
    model.card.append(ModelBudgetExceeded())
    assert pipeline.process(run.pk, model) == "failed"
    assert fresh(run).error_code == "model_output_too_long"


def test_strings_are_sanitized_and_a_blank_required_text_is_invalid():
    run, model = make_run(), FakeModel()

    def dirty(data):
        data["fields"][FIELD_IDS[0]]["evidence"] = "  Bright​  window\x00 light.\n\n"

    model.card.append(card_reply_with(dirty))
    assert pipeline.process(run.pk, model) == "succeeded"
    assert fresh(run).result["answers"][0]["evidence"] == "Bright window light."

    run, model = make_run(), FakeModel()
    summary = json.loads(model.valid_summary().content)
    summary["content_description"] = "​ \x00 "
    model.summary.append(reply(json.dumps(summary)))
    assert pipeline.process(run.pk, model) == "failed"
    assert fresh(run).error_code == "model_output_invalid"


def test_a_partial_answer_is_never_saved_as_a_success():
    run, model = make_run(), FakeModel()
    model.summary.append(reply("{}"))  # the card is fine, the summary is not
    assert pipeline.process(run.pk, model) == "failed"
    run = fresh(run)
    assert run.result is None
    assert run.status == AnalysisRun.Status.FAILED
    assert run.submission.primary_analysis_run_id is None


def test_a_broken_reply_wins_over_an_outage_on_the_other_call():
    run, model = make_run(), FakeModel()
    model.card.append(reply("nope"))
    model.summary.append(ModelUnavailable("timeout"))
    assert pipeline.process(run.pk, model) == "failed"  # no retry: the reply was unusable
    assert fresh(run).error_code == "model_output_invalid"


def test_raw_replies_never_reach_the_logs(caplog):
    run, model = make_run(), FakeModel()
    model.card.append(reply("SECRET-RAW-REPLY"))
    caplog.set_level("DEBUG")
    pipeline.process(run.pk, model)
    assert "SECRET-RAW-REPLY" not in caplog.text
    assert fresh(run).attempts.get().raw_card_reply == "SECRET-RAW-REPLY"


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
        model.summary.append(error)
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


def test_only_the_failed_call_is_redone_when_the_other_one_already_succeeded():
    run, model = make_run(), FakeModel()
    model.summary.append(ModelUnavailable("http", 503))
    assert pipeline.process(run.pk, model) == "queued"
    waiting = fresh(run)
    assert set(waiting.partial_results) >= {"card"} and "summary" not in waiting.partial_results

    make_due(run)
    assert pipeline.process(run.pk, model) == "succeeded"
    assert len(model.calls_named("full_card")) == 1  # the valid card was kept
    assert len(model.calls_named("photo_summary")) == 2
    run = fresh(run)
    assert run.partial_results is None and run.result["answers"][0]["confidence"] is not None
    second = attempts(run)[1]
    assert second.calls["card"]["status"] == "reused"
    assert second.calls["summary"]["status"] == "ok"
    assert second.raw_card_reply is None  # nothing new came back for the reused half


def test_the_valid_summary_is_kept_when_the_card_call_is_retried():
    run, model = make_run(context="Bright enough?"), FakeModel()
    model.card.append(ModelUnavailable("timeout"))
    assert pipeline.process(run.pk, model) == "queued"
    make_due(run)
    assert pipeline.process(run.pk, model) == "succeeded"
    assert len(model.calls_named("photo_summary")) == 1
    assert len(model.calls_named("full_card")) == 2
    assert fresh(run).result["photo_summary"]["response_to_user"] == RESPONSE


def test_a_kept_half_from_an_older_prompt_is_not_reused(monkeypatch):
    run, model = make_run(), FakeModel()
    model.summary.append(ModelUnavailable("timeout"))
    pipeline.process(run.pk, model)
    monkeypatch.setattr(card_analysis, "PROMPT_VERSION", "card-answer-next")
    make_due(run)
    assert pipeline.process(run.pk, model) == "succeeded"
    assert len(model.calls_named("full_card")) == 2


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

    late = pipeline.run_try(fresh(run), FakeModel({i: "0" for i in FIELD_IDS}))  # A wakes up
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
    model.summary.append(ModelUnavailable("http", 429))
    pipeline.process(run.pk, model)
    assert not health.is_down()


def test_worker_outcomes_feed_the_health_state(settings):
    settings.MODEL_DOWN_FAILURE_THRESHOLD = 2
    for _ in range(2):
        run, model = make_run(), FakeModel()
        model.card.append(ModelUnavailable("connection"))
        model.summary.append(ModelUnavailable("connection"))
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
