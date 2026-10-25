# /// script
# requires-python = ">=3.12"
# dependencies = [
#   "openai>=1.40", "python-dotenv>=1.0", "pandas>=2.2", "pydantic>=2.7", "httpx>=0.27",
#   "numpy>=2.0", "pillow>=10.4", "opencv-python-headless>=4.10", "scikit-image>=0.24",
# ]
# ///
"""Phase 1: which visual-appeal elements and code measurements are relevant?

A candidate is relevant if it separates Capital One's Do photos from its Don't
photos. Candidates are the 10 elements from the generic prompt in
scripts/unsplash/score_elements.py (reused unchanged) and every code
measurement from measure.py.

Two tests; passing either makes a candidate relevant:
  overall      AUC of at least 0.70 over all Do vs. all Don't photos. For Qwen
               scores, every repeat must also reach 0.65, so a lucky run does
               not count. A bootstrap interval is shown so weak results are visible.
  within pair  in the Do/Don't pairs whose rule the candidate relates to, the
               Don't scores worse than its Do. Needs at least 2 such pairs and
               a win rate of 0.75.

Measurements have no built-in good direction, so their AUC is reported in the
direction that separates best ("Don't is higher" or "lower"). With 32 photos,
picking the direction this way flatters weak measurements a little.

The images are fitted and tested on the same 32 photos, so this is a fit, not
a prediction for new photos.

Needs:
  data/brand_eval/images/   from prepare_images.py
  .env at the repo root with QWEN_BASE_URL, QWEN_API_KEY, QWEN_MODEL

Outputs (in data/brand_eval/, which Git ignores):
  measurements.csv          one row per photo
  appeal_scores.jsonl       one Qwen result per photo and repeat; done ones are skipped
  relevance.csv             one row per candidate

Run from the repo root:
  uv run scripts/brand_eval/relevance.py               # score (3 repeats) and analyze
  uv run scripts/brand_eval/relevance.py --analyze-only
"""

import argparse
import csv
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "unsplash"))
from score_elements import ELEMENTS, build_prompt, judge_photo, load_client  # noqa: E402

from measure import DEFINITIONS, load, measure, photo_basics  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
LABELS_CSV = Path(__file__).parent / "capone_labels.csv"
WORK_DIR = REPO_ROOT / "data" / "brand_eval"
IMAGE_DIR = WORK_DIR / "images"
MEASUREMENTS_CSV = WORK_DIR / "measurements.csv"
SCORES_JSONL = WORK_DIR / "appeal_scores.jsonl"
RELEVANCE_CSV = WORK_DIR / "relevance.csv"

OVERALL_AUC = 0.70
REPEAT_AUC = 0.65
PAIR_WIN_RATE = 0.75
MIN_PAIRS = 2
BOOTSTRAP = 2000
SEED = 42

# Which brand elements each candidate speaks to, for the within-pair test.
# Brand element ids match expected_elements in capone_labels.csv.
RELATES_TO = {
    "subject": ["focal_point"],
    "quality_of_light": ["lighting"],
    "direction_of_light": ["lighting"],
    "contrast_brightness": ["exposure", "lighting"],
    "sharpness": ["sharpness", "depth_of_field"],
    "depth_of_field": ["depth_of_field"],
    "composition": ["composition", "perspective"],
    "color": ["color", "natural_editing"],
    "sense_of_moment": ["authentic_moment"],
    "impact": [],
    "brightness": ["exposure", "lighting"],
    "shadow_share": ["exposure", "lighting"],
    "highlight_share": ["exposure", "lighting"],
    "contrast": ["exposure", "lighting"],
    "sharpness_measured": ["sharpness", "depth_of_field"],
    "noise_sigma": ["sharpness"],
    "clutter": ["environment"],
    "colorfulness": ["color", "natural_editing"],
}


def load_labels() -> pd.DataFrame:
    labels = pd.read_csv(LABELS_CSV, dtype=str).fillna("")
    labels = labels[labels["in_scope"] == "yes"].copy()
    labels["stem"] = labels["file"].map(lambda f: Path(f).stem)
    labels["is_do"] = labels["truth"] == "compliant"
    return labels.reset_index(drop=True)


def measure_all(labels: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for stem in labels["stem"]:
        path = IMAGE_DIR / f"{stem}.jpg"
        rows.append({"stem": stem, **photo_basics(path), **measure(load(path))})
    table = pd.DataFrame(rows)
    table.to_csv(MEASUREMENTS_CSV, index=False)
    return table


def done_keys() -> set[tuple[str, int]]:
    if not SCORES_JSONL.exists():
        return set()
    with SCORES_JSONL.open(encoding="utf-8") as f:
        return {(r["stem"], r["repeat"]) for r in map(json.loads, filter(str.strip, f))}


def score_all(labels: pd.DataFrame, repeats: int, workers: int) -> None:
    client, model = load_client()
    prompt = build_prompt()
    done = done_keys()
    todo = [(stem, rep) for rep in range(1, repeats + 1) for stem in labels["stem"] if (stem, rep) not in done]
    print(f"Qwen scoring: {len(todo)} to go ({len(done)} already done)")
    lock = threading.Lock()

    def one(stem: str, rep: int) -> str:
        judgment = judge_photo(client, model, prompt, (IMAGE_DIR / f"{stem}.jpg").read_bytes())
        record = {"stem": stem, "repeat": rep, "model": model, **judgment.model_dump()}
        with lock, SCORES_JSONL.open("a", encoding="utf-8") as out:
            out.write(json.dumps(record) + "\n")
        return " ".join(str(v["score"]) for v in record["elements"].values())

    failures = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(one, stem, rep): (stem, rep) for stem, rep in todo}
        for i, future in enumerate(as_completed(futures), start=1):
            stem, rep = futures[future]
            try:
                print(f"[{i}/{len(todo)}] {stem} r{rep} [{future.result()}]")
            except Exception as error:  # keep going; failed ones are retried on the next run
                failures += 1
                print(f"[{i}/{len(todo)}] {stem} r{rep} failed: {error}")
    if failures:
        print(f"{failures} failed. Run again to retry them.")


def load_scores() -> pd.DataFrame:
    with SCORES_JSONL.open(encoding="utf-8") as f:
        records = [json.loads(line) for line in f if line.strip()]
    rows = [{"stem": r["stem"], "repeat": r["repeat"], **{e: r["elements"][e]["score"] for e in ELEMENTS}} for r in records]
    return pd.DataFrame(rows).drop_duplicates(["stem", "repeat"], keep="last")


def auc(do_values: np.ndarray, dont_values: np.ndarray) -> float:
    """Chance that a random Do scores higher than a random Don't (ties count half)."""
    diff = do_values[:, None] - dont_values[None, :]
    return float((diff > 0).mean() + 0.5 * (diff == 0).mean())


def bootstrap_interval(do_values: np.ndarray, dont_values: np.ndarray, flip: bool) -> tuple[float, float]:
    rng = np.random.default_rng(SEED)
    values = []
    for _ in range(BOOTSTRAP):
        a = auc(rng.choice(do_values, len(do_values)), rng.choice(dont_values, len(dont_values)))
        values.append(1 - a if flip else a)
    return float(np.percentile(values, 2.5)), float(np.percentile(values, 97.5))


def within_pairs(labels: pd.DataFrame, values: pd.Series, candidate: str, higher_is_better: bool) -> dict:
    """Compare each targeted Don't with the Do in its pair."""
    related = set(RELATES_TO[candidate])
    diffs = []
    for _, group in labels.groupby("pair_id"):
        dos, donts = group[group["is_do"]], group[~group["is_do"]]
        if dos.empty or donts.empty:
            continue
        for _, dont in donts.iterrows():
            if related & set(filter(None, dont["expected_elements"].split(";"))):
                diffs.append(values[dos["stem"]].mean() - values[dont["stem"]])
    if not diffs:
        return {"pairs": 0, "pair_win_rate": np.nan, "pair_pass": False}
    diffs = np.array(diffs)
    if not higher_is_better:  # measurements: count wins in whichever direction most pairs agree on
        direction = 1 if (diffs > 0).sum() >= (diffs < 0).sum() else -1
        diffs = diffs * direction
    win_rate = float((diffs > 0).mean() + 0.5 * (diffs == 0).mean())
    return {"pairs": len(diffs), "pair_win_rate": round(win_rate, 2),
            "pair_pass": len(diffs) >= MIN_PAIRS and win_rate >= PAIR_WIN_RATE}


def analyze(labels: pd.DataFrame, measurements: pd.DataFrame, scores: pd.DataFrame) -> pd.DataFrame:
    is_do = labels.set_index("stem")["is_do"]
    rows = []

    mean_scores = scores.groupby("stem")[list(ELEMENTS)].mean()
    for element in ELEMENTS:
        values = mean_scores[element]
        do_v, dont_v = values[is_do[is_do].index].to_numpy(), values[is_do[~is_do].index].to_numpy()
        overall = auc(do_v, dont_v)
        per_repeat = []
        for _, rep in scores.groupby("repeat"):
            rv = rep.set_index("stem")[element]
            per_repeat.append(auc(rv[rv.index.isin(is_do[is_do].index)].to_numpy(),
                                  rv[rv.index.isin(is_do[~is_do].index)].to_numpy()))
        low, high = bootstrap_interval(do_v, dont_v, flip=False)
        rows.append({
            "candidate": element, "kind": "qwen appeal score", "direction": "Do higher (by design)",
            "auc": round(overall, 2), "auc_low": round(low, 2), "auc_high": round(high, 2),
            "worst_repeat_auc": round(min(per_repeat), 2), "repeats": len(per_repeat),
            "overall_pass": overall >= OVERALL_AUC and min(per_repeat) >= REPEAT_AUC,
            **within_pairs(labels, values, element, higher_is_better=True),
        })

    by_stem = measurements.set_index("stem")
    for name in DEFINITIONS:
        candidate = "sharpness_measured" if name == "sharpness" else name
        values = by_stem[name]
        do_v, dont_v = values[is_do[is_do].index].to_numpy(), values[is_do[~is_do].index].to_numpy()
        raw = auc(do_v, dont_v)
        flip = raw < 0.5
        low, high = bootstrap_interval(do_v, dont_v, flip=flip)
        oriented = 1 - raw if flip else raw
        rows.append({
            "candidate": candidate, "kind": "code measurement",
            "direction": "Don't higher" if flip else "Don't lower",
            "auc": round(oriented, 2), "auc_low": round(low, 2), "auc_high": round(high, 2),
            "worst_repeat_auc": np.nan, "repeats": 0,
            "overall_pass": oriented >= OVERALL_AUC,
            **within_pairs(labels, values, candidate, higher_is_better=False),
        })

    table = pd.DataFrame(rows)
    table["relevant"] = table["overall_pass"] | table["pair_pass"]
    table["relates_to"] = table["candidate"].map(lambda c: ", ".join(RELATES_TO[c]) or "(no brand rule)")
    table = table.sort_values(["relevant", "auc"], ascending=False)
    table.to_csv(RELEVANCE_CSV, index=False)
    return table


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--workers", type=int, default=4, help="parallel Qwen calls")
    parser.add_argument("--analyze-only", action="store_true")
    args = parser.parse_args()

    WORK_DIR.mkdir(parents=True, exist_ok=True)
    labels = load_labels()
    print(f"Photos in scope: {len(labels)} ({labels['is_do'].sum()} Do, {(~labels['is_do']).sum()} Don't)")
    measurements = measure_all(labels)
    if not args.analyze_only:
        score_all(labels, args.repeats, args.workers)

    scores = load_scores()
    scores = scores[scores["stem"].isin(labels["stem"])]
    complete = scores.groupby("stem")["repeat"].nunique()
    print(f"Qwen scores: {len(scores)} results, repeats per photo {complete.min()} to {complete.max()}")

    table = analyze(labels, measurements, scores)
    shown = table[["candidate", "kind", "relevant", "auc", "auc_low", "auc_high", "worst_repeat_auc",
                   "overall_pass", "pairs", "pair_win_rate", "pair_pass", "direction", "relates_to"]]
    print("\nRELEVANCE (fit on the same 32 photos; an upper bound, not a prediction)")
    print(shown.to_string(index=False))
    print(f"\nWrote {RELEVANCE_CSV}")


if __name__ == "__main__":
    main()
