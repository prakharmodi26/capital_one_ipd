"""One brand match score per photo, from the answers to its answer card.

The score is the weighted average of the criterion scores, where a high-weight
criterion counts 3 times, medium 2 and low 1. `cannot_assess` and `not_applicable`
answers are left out, not counted as 0. It is a number to sort and compare by, not a
pass or fail (ADR 0018). Must-pass criteria that scored 25 or 0 are listed next to it
so a high average never hides them.

Worked out when a run is read, so it never changes the stored result and old runs get
it too. Changing the formula means bumping SCORE_VERSION.
"""

SCORE_VERSION = "score-1"
WEIGHT_POINTS = {"high": 3, "medium": 2, "low": 1}
LOW_SCORE = 25


def brand_score(answers: list[dict] | None) -> dict | None:
    """The score for one photo, or None when there are no answers yet."""
    if not answers:
        return None
    scored = [a for a in answers if a.get("score") is not None]
    total_weight = sum(WEIGHT_POINTS[a["weight"]] for a in scored)
    score = (
        round(sum(WEIGHT_POINTS[a["weight"]] * a["score"] for a in scored) / total_weight)
        if total_weight
        else None
    )
    return {
        "score_version": SCORE_VERSION,
        "score": score,
        "scored_count": len(scored),
        "not_scored_count": len(answers) - len(scored),
        "low_must_pass": [
            {"id": a["id"], "name": a["name"], "score": a["score"]}
            for a in scored
            if a["must_pass"] and a["score"] <= LOW_SCORE
        ],
    }
