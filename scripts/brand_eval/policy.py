"""Fixed verdict rules. No AI here: given element statuses, measurements and
universal checks, these functions always return the same verdict.

Verdict:
  not aligned   a universal check fails, or a "must" element fails
  needs review  a "should" element fails, a "must" element is unclear, a
                "flag" element fails or is unclear, a watermark is visible, or
                Qwen and a measurement disagree
  aligned       otherwise ("should" elements that are unclear are only noted)
"""

from guideline import Guideline, Limit

MIN_SHORT_SIDE = 400  # pixels; a placeholder universal minimum, calibrated later

# The default non-LLM stage: measurement limits every brand gets unless its
# Markdown replaces them (a Limit line for the same measurement) or switches
# them off ("- Limit: <measurement> off"). Values were chosen by fit_limits.py
# from Capital One's Do and Don't examples, the only labeled photos we have
# (see docs/research/experiments/capital-one-eval.md).
DEFAULT_LIMITS = {
    "exposure": [Limit("brightness", "below", 0.392), Limit("shadow_share", "above", 0.151)],
    "color": [Limit("colorfulness", "above", 56)],
}

ALIGNED, REVIEW, NOT_ALIGNED = "aligned", "needs review", "not aligned"


def universal_checks(basics: dict, ai_metadata: bool) -> dict:
    """Checks that apply to every brand. Each True value is a problem."""
    return {"too_small": basics["short_side"] < MIN_SHORT_SIDE, "ai_metadata": ai_metadata}


def effective_limits(guideline: Guideline) -> dict[str, list[Limit]]:
    """Default limits, overridden by the brand's Markdown, for elements the guideline has.

    A Limit line in the Markdown replaces the default for the same measurement
    (wherever the default was attached); "off" removes it.
    """
    ids = {e.id for e in guideline.elements}
    overridden = {limit.measurement for e in guideline.elements for limit in e.limits}
    switched_off = {m for e in guideline.elements for m in e.limits_off}
    limits = {element_id: [l for l in defaults if l.measurement not in overridden | switched_off]
              for element_id, defaults in DEFAULT_LIMITS.items() if element_id in ids}
    for element in guideline.elements:
        limits.setdefault(element.id, []).extend(element.limits)
    return {element_id: chosen for element_id, chosen in limits.items() if chosen}


def code_statuses(guideline: Guideline, measurements: dict) -> dict[str, tuple[str, list[str]]]:
    """The non-LLM stage: for each element with limits, the worst limit status and which limits tripped."""
    results = {}
    order = {"pass": 0, "review": 1, "fail": 2}
    for element_id, limits in effective_limits(guideline).items():
        worst, tripped = "pass", []
        for limit in limits:
            status = limit.status(measurements[limit.measurement])
            if status != "pass":
                tripped.append(f"{limit.measurement}={measurements[limit.measurement]} ({status}: {limit.describe()})")
            worst = max(worst, status, key=order.get)
        results[element_id] = (worst, tripped)
    return results


def code_only_statuses(guideline: Guideline, measurements: dict) -> dict[str, str]:
    """The code-only method: elements with limits are judged by them; the rest
    cannot be checked by code and are left as "unchecked" (treated as passing)."""
    mapping = {"pass": "pass", "review": "unclear", "fail": "fail"}
    statuses = {e.id: "unchecked" for e in guideline.elements}
    for element_id, (status, _) in code_statuses(guideline, measurements).items():
        statuses[element_id] = mapping[status]
    return statuses


def cross_check(guideline: Guideline, qwen_statuses: dict[str, str], measurements: dict) -> tuple[dict[str, str], list[str]]:
    """Where Qwen and the measurements clearly disagree, the element becomes unclear."""
    statuses = dict(qwen_statuses)
    conflicts = []
    for element_id, (code, tripped) in code_statuses(guideline, measurements).items():
        qwen = qwen_statuses.get(element_id)
        if qwen == "pass" and code == "fail":
            statuses[element_id] = "unclear"
            conflicts.append(f"{element_id}: Qwen says pass but {'; '.join(tripped)}")
        elif qwen == "fail" and code == "pass":
            statuses[element_id] = "unclear"
            conflicts.append(f"{element_id}: Qwen says fail but the measurements are within limits")
    return statuses, conflicts


def verdict(guideline: Guideline, statuses: dict[str, str], universal: dict | None = None,
            watermark: bool = False, conflicts: list[str] | None = None,
            level_overrides: dict[str, str] | None = None) -> tuple[str, list[str]]:
    """Returns the verdict and the reasons behind it."""
    levels = {e.id: e.level for e in guideline.elements} | (level_overrides or {})
    reject, review = [], []

    for name, problem in (universal or {}).items():
        if problem:
            reject.append(f"universal: {name}")
    for element_id, status in statuses.items():
        level = levels[element_id]
        if status == "fail" and level == "must":
            reject.append(f"{element_id} failed (must)")
        elif status == "fail":
            review.append(f"{element_id} failed ({level})")
        elif status == "unclear" and level in ("must", "flag"):
            review.append(f"{element_id} unclear ({level})")
    if watermark:
        review.append("watermark visible")
    review.extend(f"conflict: {c}" for c in conflicts or [])

    if reject:
        return NOT_ALIGNED, reject + review
    if review:
        return REVIEW, review
    return ALIGNED, []
