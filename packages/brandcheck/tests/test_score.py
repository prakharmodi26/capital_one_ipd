from brandcheck.score import brand_score


def answer(score, weight="medium", must_pass=False, id_="c"):
    return {"id": id_, "name": id_, "weight": weight, "must_pass": must_pass, "score": score}


def test_no_answers_means_no_score():
    assert brand_score([]) is None
    assert brand_score(None) is None


def test_weighted_average_high_counts_three_times():
    result = brand_score([answer(100, "high"), answer(0, "low")])
    assert result["score"] == 75  # (3*100 + 1*0) / 4


def test_halves_round_up():
    result = brand_score([answer(25, "low"), answer(0, "low")])
    assert result["score"] == 13  # 12.5


def test_cannot_assess_is_left_out_not_zero():
    result = brand_score([answer(100), answer(None)])
    assert result["score"] == 100
    assert result["scored_count"] == 1
    assert result["not_scored_count"] == 1


def test_must_pass_below_100_caps_the_score():
    answers = [answer(100, "high", id_=f"a{i}") for i in range(9)]
    answers.append(answer(50, "high", must_pass=True, id_="strict"))
    result = brand_score(answers)
    assert result["uncapped_score"] == 95
    assert result["score"] == 60
    assert result["capped"] is True
    assert result["must_pass_misses"] == [{"id": "strict", "name": "strict", "score": 50}]


def test_worst_must_pass_miss_sets_the_cap():
    answers = [answer(100, "high", id_=f"a{i}") for i in range(20)]
    answers += [answer(75, must_pass=True, id_="x"), answer(25, must_pass=True, id_="y")]
    assert brand_score(answers)["score"] == 40


def test_cap_never_raises_a_low_score():
    result = brand_score([answer(0, "high"), answer(75, "low", must_pass=True)])
    assert result["score"] == 19
    assert result["capped"] is False
