"""Run photos through the brand-check pipeline (Pipeline 1).

    python pipeline_demo.py photo1.png photo2.png          # asks Qwen and saves its answers
    python pipeline_demo.py photo1.png photo2.png --saved  # reuses saved answers, no Qwen needed
"""

import argparse
import json
from pathlib import Path

from measure import load, measure

SAVED = Path(__file__).parent / "qwen_answers.json"
BRAND_COLORS = ["#004879", "#d03027"]  # placeholders, swap for the official palette

RULES = [
    {"id": "bright_light", "name": "Bright light, few dark shadows", "who": "Qwen, checked by code"},
    {"id": "natural_light", "name": "No harsh, filtered or unnatural light", "who": "Qwen"},
    {"id": "sharp_focus", "name": "Crisp, clear detail", "who": "code"},
    {"id": "uncluttered", "name": "Bright, airy, not cluttered", "who": "Qwen"},
    {"id": "not_oversaturated", "name": "No overly strong colors", "who": "code"},
    {"id": "candid_mood", "name": "Real moment, not overly posed", "who": "Qwen score"},
    {"id": "no_illustration", "name": "No drawings on top of the photo", "who": "Qwen", "must_pass": True},
    {"id": "no_ai_imagery", "name": "No AI-made imagery", "who": "Qwen, flag only", "must_pass": True},
]

# Example cut-offs, picked from a few guideline photos. Not calibrated.
DARK_BRIGHTNESS = 0.40
HEAVY_SHADOW = 0.30
MIN_SHARPNESS = 80
MAX_COLORFULNESS = 65
CANDID_PASS, CANDID_FAIL = 0.60, 0.40


def get_qwen_answer(path, use_saved):
    saved = json.loads(SAVED.read_text()) if SAVED.exists() else {}
    name = Path(path).name
    if use_saved:
        return saved.get(name)
    from qwen import ask_qwen  # only loaded when we really call Qwen

    answer = ask_qwen(path)
    saved[name] = answer
    SAVED.write_text(json.dumps(saved, indent=2))
    return answer


def check(path, use_saved=False):
    numbers = measure(load(path), BRAND_COLORS)
    qwen = get_qwen_answer(path, use_saved)
    results = {}

    # Rules the code decides on its own
    if numbers["sharpness"] >= MIN_SHARPNESS:
        results["sharp_focus"] = ("pass", f"Sharpness {numbers['sharpness']}")
    else:
        results["sharp_focus"] = ("unsure", f"Sharpness {numbers['sharpness']} is low, could be blur")

    if numbers["colorfulness"] <= MAX_COLORFULNESS:
        results["not_oversaturated"] = ("pass", f"Colorfulness {numbers['colorfulness']}")
    else:
        results["not_oversaturated"] = ("fail", f"Colorfulness {numbers['colorfulness']} is above {MAX_COLORFULNESS}")

    # Rules Qwen decides
    if qwen is None:
        for rule_id in ("bright_light", "natural_light", "uncluttered", "candid_mood", "no_illustration", "no_ai_imagery"):
            results[rule_id] = ("unsure", "No Qwen answer for this photo")
    else:
        for rule_id in ("bright_light", "natural_light", "uncluttered"):
            results[rule_id] = (qwen[rule_id]["status"], "Qwen: " + qwen[rule_id]["reason"])
        results["candid_mood"] = mood_result(qwen.get("candid_score"))
        if qwen["illustration_overlay"]:
            results["no_illustration"] = ("fail", "Qwen: drawings on top of the photo")
        else:
            results["no_illustration"] = ("pass", "Qwen: no drawings on top")
        if qwen["ai_suspected"]:  # only ever flags for a person, never fails on its own
            results["no_ai_imagery"] = ("unsure", "Qwen thinks it might be AI-made, a person should check")
        else:
            results["no_ai_imagery"] = ("pass", "Qwen: nothing looks AI-made")
        cross_check(results, numbers)

    return decide(path, numbers, results, qwen)


def mood_result(score):
    if score is None:
        return ("unsure", "No mood score")
    if score >= CANDID_PASS:
        return ("pass", f"Candid score {score}")
    if score <= CANDID_FAIL:
        return ("fail", f"Candid score {score}, looks posed")
    return ("unsure", f"Candid score {score} is too close to call")


def cross_check(results, numbers):
    """If Qwen and the numbers disagree, the rule becomes unsure."""
    status, reason = results["bright_light"]
    dark = numbers["brightness"] < DARK_BRIGHTNESS or numbers["shadow_share"] > HEAVY_SHADOW
    if status == "pass" and dark:
        results["bright_light"] = (
            "unsure",
            f"{reason} BUT the numbers say dark: brightness {numbers['brightness']}, "
            f"deep shadow {numbers['shadow_share']:.0%}. A person should check.",
        )
    elif status == "fail" and not dark:
        results["bright_light"] = ("unsure", f"{reason} BUT the numbers look bright. A person should check.")


def decide(path, numbers, results, qwen):
    """Fixed rules, not AI, make the final call."""
    rows = [{**rule, "status": results[rule["id"]][0], "reason": results[rule["id"]][1]} for rule in RULES]
    passed = sum(row["status"] == "pass" for row in rows)
    must_pass_failed = [row["name"] for row in rows if row.get("must_pass") and row["status"] == "fail"]
    statuses = {row["status"] for row in rows}

    if "fail" in statuses:
        verdict = "not aligned"
    elif "unsure" in statuses:
        verdict = "needs review"
    else:
        verdict = "aligned"

    return {
        "photo": Path(path).name,
        "verdict": verdict,
        "score": round(100 * passed / len(rows)),
        "passed": passed,
        "checked": len(rows),
        "must_pass_failed": must_pass_failed,
        "rules": rows,
        "measurements": numbers,
        "mood_words": (qwen or {}).get("mood_words", []),
    }


MARK = {"pass": "\u2713", "fail": "\u2717", "unsure": "?"}


def print_result(r):
    print(f"\n{r['photo']}")
    print(f"  Brand match: {r['score']}%  ({r['passed']} of {r['checked']} rules passed)")
    for row in r["rules"]:
        if row["status"] != "pass":
            print(f"    {MARK[row['status']]} {row['name']}: {row['reason']}")
    failed = r["must_pass_failed"]
    print(f"  Must-pass rules: {'FAILED: ' + ', '.join(failed) if failed else 'all OK'}")
    print(f"  Result: {r['verdict'].upper()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("photos", nargs="+")
    parser.add_argument("--saved", action="store_true", help="reuse saved Qwen answers instead of calling Qwen")
    args = parser.parse_args()

    for photo in args.photos:
        print_result(check(photo, use_saved=args.saved))