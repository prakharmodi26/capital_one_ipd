"""One brand match score per photo, from the answers to its answer card.

The score is the weighted average of the criterion scores, where a high-weight
criterion counts 3 times, medium 2 and low 1. `cannot_assess` and `not_applicable`
answers are left out, not counted as 0. It is a number to sort and compare by, not a
pass or fail (ADR 0018 in the project repo). A must-pass criterion is meant to be met fully, so any
must-pass criterion below 100 is listed next to the score and caps it: the lower the
worst must-pass score, the lower the cap (MUST_PASS_CAPS). A photo that breaks a strict
rule never shows a high match. The average before the cap is kept as `uncapped_score`.

Worked out when a run is read, so it never changes the stored result and old runs get
it too. Changing the formula means bumping SCORE_VERSION.
"""

import math

SCORE_VERSION = "score-2"
WEIGHT_POINTS = {"high": 3, "medium": 2, "low": 1}
# Worst must-pass score -> highest brand match allowed. 100 means no cap.
MUST_PASS_CAPS = {75: 80, 50: 60, 25: 40, 0: 40}


def brand_score(answers: list[dict] | None) -> dict | None:
    """The score for one photo, or None when there are no answers yet."""
    if not answers:
        return None
    scored = [a for a in answers if a.get("score") is not None]
    total_weight = sum(WEIGHT_POINTS[a["weight"]] for a in scored)
    average = (
        # Halves round up (12.5 -> 13), unlike Python's round().
        math.floor(
            sum(WEIGHT_POINTS[a["weight"]] * a["score"] for a in scored) / total_weight + 0.5
        )
        if total_weight
        else None
    )
    must_pass_misses = [
        {"id": a["id"], "name": a["name"], "score": a["score"]}
        for a in scored
        if a["must_pass"] and a["score"] < 100
    ]
    cap = min((MUST_PASS_CAPS[m["score"]] for m in must_pass_misses), default=None)
    capped = cap is not None and average > cap
    return {
        "score_version": SCORE_VERSION,
        "score": cap if capped else average,
        "uncapped_score": average,
        "capped": capped,
        "cap": cap,
        "scored_count": len(scored),
        "not_scored_count": len(answers) - len(scored),
        "must_pass_misses": must_pass_misses,
    }
