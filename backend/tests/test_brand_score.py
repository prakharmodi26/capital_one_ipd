"""ADR 0018: one weighted brand match score per photo, worked out when the run is read."""

import pytest

from modules.analysis import pipeline
from modules.analysis.brand_score import brand_score
from tests.analysis_helpers import FIELD_IDS, FakeModel, make_run
from tests.test_api_basics import login

API = "/api/v1"


def answer(id, weight, score, must_pass=False):
    return {"id": id, "name": id.title(), "weight": weight, "must_pass": must_pass, "score": score}


# ---------- the formula ----------


def test_high_counts_three_times_medium_twice_and_low_once():
    answers = [answer("a", "high", 100), answer("b", "medium", 50), answer("c", "low", 0)]
    # (3 * 100 + 2 * 50 + 1 * 0) / (3 + 2 + 1) = 66.7
    assert brand_score(answers)["score"] == 67


def test_cannot_assess_and_not_applicable_are_left_out_not_counted_as_zero():
    answers = [answer("a", "high", 100), answer("b", "high", None), answer("c", "low", None)]
    result = brand_score(answers)
    assert result["score"] == 100
    assert (result["scored_count"], result["not_scored_count"]) == (1, 2)


def test_a_broken_must_pass_caps_the_score_at_40_even_when_the_average_is_high():
    answers = [answer(f"ok{i}", "high", 100) for i in range(9)]
    answers += [answer("light", "high", 0, must_pass=True)]
    result = brand_score(answers)
    assert result["uncapped_score"] == 90
    assert (result["score"], result["capped"], result["cap"]) == (40, True, 40)
    assert result["must_pass_misses"] == [{"id": "light", "name": "Light", "score": 0}]


@pytest.mark.parametrize("must_pass_score,cap", [(75, 80), (50, 60), (25, 40), (0, 40)])
def test_any_must_pass_below_100_caps_the_score_and_lower_means_a_lower_cap(must_pass_score, cap):
    answers = [answer(f"ok{i}", "high", 100) for i in range(19)]
    answers += [answer("light", "high", must_pass_score, must_pass=True)]
    result = brand_score(answers)
    assert result["uncapped_score"] > cap
    assert (result["score"], result["cap"], result["capped"]) == (cap, cap, True)


def test_the_worst_must_pass_sets_the_cap():
    answers = [answer(f"ok{i}", "high", 100) for i in range(9)]
    answers += [
        answer("light", "high", 75, must_pass=True),
        answer("art", "high", 50, must_pass=True),
    ]
    result = brand_score(answers)
    assert result["cap"] == 60
    assert [m["id"] for m in result["must_pass_misses"]] == ["light", "art"]


def test_the_cap_never_raises_a_score_that_is_already_lower():
    answers = [answer("light", "high", 0, must_pass=True), answer("focus", "high", 25)]
    result = brand_score(answers)
    assert (result["score"], result["uncapped_score"], result["capped"]) == (13, 13, False)
    assert result["cap"] == 40


def test_with_every_must_pass_at_100_there_is_no_cap():
    answers = [answer("light", "high", 100, must_pass=True), answer("b", "low", 25)]
    result = brand_score(answers)
    assert result["score"] == result["uncapped_score"] == 81
    assert (result["capped"], result["cap"], result["must_pass_misses"]) == (False, None, [])


def test_no_numbers_gives_a_null_score_and_no_answers_gives_nothing():
    assert brand_score([answer("a", "high", None)])["score"] is None
    assert brand_score([]) is None
    assert brand_score(None) is None


def test_the_formula_is_versioned():
    assert brand_score([answer("a", "low", 75)])["score_version"] == "score-2"


# ---------- the API ----------


@pytest.mark.django_db
def test_a_run_shows_its_brand_score_next_to_the_answers():
    run = make_run()
    scores = {i: "100" for i in FIELD_IDS} | {"bright_readable_lighting": "0"}
    assert pipeline.process(run.pk, FakeModel(scores)) == "succeeded"
    client = login("uploader@example.com", "pw-12345-xyz")[0]
    detail = client.get(f"{API}/analysis-runs/{run.pk}").json()["data"]

    score = detail["brand_score"]
    assert score["capped"] is True and score["score"] == 40
    assert score["uncapped_score"] > 40
    assert score["scored_count"] == len(detail["result"]["answers"])
    assert [c["id"] for c in score["must_pass_misses"]] == ["bright_readable_lighting"]
    # Worked out on read: the stored result is unchanged.
    run.refresh_from_db()
    assert "brand_score" not in run.result
    assert not {key for key in detail if "verdict" in key}


@pytest.mark.django_db
def test_a_run_without_answers_has_a_null_brand_score():
    run = make_run()
    client = login("uploader@example.com", "pw-12345-xyz")[0]
    assert client.get(f"{API}/analysis-runs/{run.pk}").json()["data"]["brand_score"] is None
