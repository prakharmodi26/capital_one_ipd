# /// script
# requires-python = ">=3.12"
# dependencies = ["pandas>=2.2", "numpy>=2.0"]
# ///
"""Fit the brand's measurement limits from its own Do and Don't photos.

For each code measurement that relevance.py marked relevant, fit a cutoff for
the guideline element it belongs to:
  - compare every Do photo with the Don't photos that break that element
    (expected_elements in capone_labels.csv)
  - the bad side comes from the guideline's rule (BAD_DIRECTION), not the data
  - the fail cutoff is the midpoint between neighboring values with the best
    balanced accuracy; ties go to the cutoff that rejects fewer Do photos
  - the review band runs from the most extreme Do photo to the fail cutoff,
    so values worse than every Do photo, but short of the cutoff, go to review

With 1 to 3 Don't photos per element these cutoffs are rough, and they are
fitted on the photos they are tested on.

Run from the repo root (prints the proposed limits; --write puts them in the guideline):
  uv run scripts/brand_eval/fit_limits.py
  uv run scripts/brand_eval/fit_limits.py --write
"""

import argparse
import re
from pathlib import Path

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).parent
LABELS_CSV = HERE / "capone_labels.csv"
GUIDELINE_MD = HERE / "guidelines" / "capital_one.md"
WORK_DIR = REPO_ROOT / "data" / "brand_eval"
MEASUREMENTS_CSV = WORK_DIR / "measurements.csv"
RELEVANCE_CSV = WORK_DIR / "relevance.csv"

# The guideline element each measurement's limit belongs to.
LIMIT_ELEMENT = {
    "brightness": "exposure",
    "shadow_share": "exposure",
    "highlight_share": "exposure",
    "contrast": "exposure",
    "sharpness": "sharpness",
    "noise_sigma": "sharpness",
    "clutter": "environment",
    "colorfulness": "color",
}
ALSO_BREAKS = {"exposure": {"exposure", "lighting"}}  # a lighting Don't also counts against exposure limits

# Which side is bad, as the guideline's own rule states it (for example "don't
# overexpose" means too many highlights is bad). The fit only picks the value,
# never the direction, so it cannot learn a rule the brand did not write.
BAD_DIRECTION = {
    "brightness": "below",
    "shadow_share": "above",
    "highlight_share": "above",
    "contrast": "above",
    "sharpness": "below",
    "noise_sigma": "above",
    "clutter": "above",
    "colorfulness": "above",
}


def fit(do_values: np.ndarray, bad_values: np.ndarray, direction: str) -> dict | None:
    """Best cutoff on the bad side; None if no Don't photo can be caught that way."""
    sign = 1 if direction == "above" else -1
    values = np.unique(np.concatenate([do_values, bad_values]))
    best = None
    for low, high in zip(values[:-1], values[1:]):
        cut = (low + high) / 2
        rejected_do = (sign * do_values > sign * cut).mean()
        caught_bad = (sign * bad_values > sign * cut).mean()
        score = (1 - rejected_do + caught_bad) / 2
        key = (score, -rejected_do)
        if best is None or key > best["key"]:
            most_extreme_do = do_values.max() if sign == 1 else do_values.min()
            review = most_extreme_do if sign * most_extreme_do < sign * cut else None
            best = {"key": key, "direction": direction, "fail": cut, "review": review,
                    "balanced_accuracy": score, "do_rejected": rejected_do, "bad_caught": caught_bad}
    return best if best and best["bad_caught"] > 0 and best["balanced_accuracy"] > 0.5 else None


def rounded(value: float) -> float:
    return float(f"{value:.3g}")


def write_limits(limits: dict[str, list[str]]) -> None:
    """Drop every existing Limit line, then add the new ones after each element's last field."""
    lines = [line for line in GUIDELINE_MD.read_text(encoding="utf-8").splitlines() if not line.startswith("- Limit:")]
    out, current = [], None
    for i, line in enumerate(lines):
        heading = re.match(r"### (\w+):", line)
        if heading or line.startswith("## "):
            current = heading.group(1) if heading else None
        out.append(line)
        last_field = line.startswith("- ") and (i + 1 == len(lines) or not lines[i + 1].startswith("- "))
        if current in limits and last_field:
            out.extend(f"- Limit: {limit}" for limit in limits[current])
    GUIDELINE_MD.write_text("\n".join(out) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true", help="replace the Limit lines in the guideline")
    parser.add_argument("--include", default="", help="comma-separated measurements to fit even though "
                        "relevance.py did not mark them relevant (a reviewer's choice, recorded in the guideline)")
    args = parser.parse_args()

    labels = pd.read_csv(LABELS_CSV, dtype=str).fillna("")
    labels = labels[labels["in_scope"] == "yes"].copy()
    labels["stem"] = labels["file"].map(lambda f: Path(f).stem)
    measurements = pd.read_csv(MEASUREMENTS_CSV).set_index("stem")
    relevance = pd.read_csv(RELEVANCE_CSV)
    relevant = set(relevance.loc[relevance["relevant"] & (relevance["kind"] == "code measurement"), "candidate"])
    relevant = {"sharpness" if c == "sharpness_measured" else c for c in relevant}
    relevant |= set(filter(None, args.include.split(",")))

    dos = labels.loc[labels["truth"] == "compliant", "stem"]
    limits: dict[str, list[str]] = {}
    print(f"Relevant measurements: {', '.join(sorted(relevant)) or 'none'}\n")
    for name in sorted(relevant):
        element = LIMIT_ELEMENT[name]
        breaks = ALSO_BREAKS.get(element, {element})
        bad = labels.loc[(labels["truth"] == "noncompliant") &
                         labels["expected_elements"].map(lambda e: bool(breaks & set(e.split(";")))), "stem"]
        if bad.empty:
            print(f"{name:16} -> {element:12} no Don't photo breaks this element; no limit")
            continue
        result = fit(measurements.loc[dos, name].to_numpy(), measurements.loc[bad, name].to_numpy(), BAD_DIRECTION[name])
        if result is None:
            print(f"{name:16} -> {element:12} its {len(bad)} Don't photo(s) are not worse than the Do photos "
                  f"in the direction the guideline names ({BAD_DIRECTION[name]}); no limit")
            continue
        limit = f"{name} fail_{result['direction']} {rounded(result['fail']):g}"
        if result["review"] is not None:
            limit += f" review_{result['direction']} {rounded(result['review']):g}"
        limits.setdefault(element, []).append(limit)
        print(f"{name:16} -> {element:12} {limit:52} balanced accuracy {result['balanced_accuracy']:.2f}, "
              f"Do rejected {result['do_rejected']:.0%}, Don't caught {result['bad_caught']:.0%} of {len(bad)} "
              f"({', '.join(bad)})")

    if args.write:
        write_limits(limits)
        print(f"\nWrote limits into {GUIDELINE_MD}")


if __name__ == "__main__":
    main()
