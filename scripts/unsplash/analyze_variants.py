# /// script
# requires-python = ">=3.12"
# dependencies = ["pandas>=2.2"]
# ///
"""Analyze Qwen's scores on the flawed copies (Experiment A).

Compares each copy against the rescored original of the same photo, and prints:
  1. Run-to-run noise: how much the originals' scores moved between the first
     scoring run and this one (with nothing changed)
  2. Control check: how much scores moved for the resaved copies
  3. Results per flaw and severity: hit rate, size of the drop, side effects,
     whether Qwen's reasons named the flaw, and category changes
  4. Mild vs. strong: whether stronger flaws drop scores more

Output (in data/unsplash_work/, which Git ignores):
  variant_results_v1.csv    one row per copy with scores, changes, and reasons

Run from the repo root:
  uv run scripts/unsplash/analyze_variants.py
"""

import json
import sys
from pathlib import Path

import pandas as pd

from flaws import FLAWS, SEVERITIES

REPO_ROOT = Path(__file__).resolve().parents[2]
WORK_DIR = REPO_ROOT / "data" / "unsplash_work"
MANIFEST_CSV = WORK_DIR / "variants.csv"
FIRST_RUN_CSV = WORK_DIR / "element_scores.csv"
PROMPT_VERSION = "v1"
RESULTS_JSONL = WORK_DIR / f"variant_scores_{PROMPT_VERSION}.jsonl"
OUT_CSV = WORK_DIR / f"variant_results_{PROMPT_VERSION}.csv"

ELEMENTS = [
    "subject", "quality_of_light", "impact", "sharpness", "sense_of_moment",
    "composition", "direction_of_light", "contrast_brightness", "color", "depth_of_field",
]
HIT_THRESHOLD = -1  # a "hit" means the primary target dropped by at least 1 point


def load_scores() -> pd.DataFrame:
    if not RESULTS_JSONL.exists():
        sys.exit("Run scripts/unsplash/score_variants.py first.")
    with RESULTS_JSONL.open(encoding="utf-8") as f:
        records = [json.loads(line) for line in f if line.strip()]

    rows = []
    for r in records:
        row = {k: r[k] for k in ["variant_id", "photo_id", "flaw", "severity", "strength", "category"]}
        for e in ELEMENTS:
            row[e] = r["elements"][e]["score"]
            row[f"{e}_reason"] = r["elements"][e]["reason"]
        rows.append(row)
    scores = pd.DataFrame(rows)

    # Keep only copies that match the current variants.csv (in case strengths changed),
    # and the latest result if a copy was scored more than once.
    manifest = pd.read_csv(MANIFEST_CSV)
    scores = scores[scores["variant_id"].isin(manifest["variant_id"])]
    return scores.drop_duplicates("variant_id", keep="last")


def add_changes(scores: pd.DataFrame) -> pd.DataFrame:
    originals = scores[scores["flaw"] == "original"].set_index("photo_id")
    merged = scores.join(originals[ELEMENTS + ["category"]], on="photo_id", rsuffix="_orig")
    for e in ELEMENTS:
        merged[f"{e}_change"] = merged[e] - merged[f"{e}_orig"]
    merged["category_changed"] = merged["category"] != merged["category_orig"]
    return merged


def reason_mentions_flaw(row: pd.Series) -> bool:
    config = FLAWS[row["flaw"]]
    text = " ".join(str(row[f"{e}_reason"]) for e in ELEMENTS).lower()
    return any(word in text for word in config["keywords"])


def print_noise(scores: pd.DataFrame) -> None:
    print("=" * 70)
    print("1. RUN-TO-RUN NOISE (originals: first run vs. this run, nothing changed)")
    if not FIRST_RUN_CSV.exists():
        print("   element_scores.csv not found, skipping.")
        return
    first = pd.read_csv(FIRST_RUN_CSV).set_index("photo_id")[ELEMENTS]
    now = scores[scores["flaw"] == "original"].set_index("photo_id")[ELEMENTS]
    common = now.index.intersection(first.index)
    diff = (now.loc[common] - first.loc[common]).abs()
    print(f"   Photos compared: {len(common)}")
    print(f"   Scores that stayed exactly the same: {(diff == 0).to_numpy().mean():.0%}")
    print(f"   Average size of change: {diff.to_numpy().mean():.2f} points")
    print("   Changes this small are noise, not a reaction to a flaw.")


def print_control(changes: pd.DataFrame) -> None:
    print("\n" + "=" * 70)
    print("2. CONTROL CHECK (resaved copies, no visible change)")
    control = changes[changes["flaw"] == "resaved"]
    deltas = control[[f"{e}_change" for e in ELEMENTS]]
    print(f"   Copies: {len(control)}")
    print(f"   Scores that stayed exactly the same: {(deltas == 0).to_numpy().mean():.0%}")
    print(f"   Average size of change: {deltas.abs().to_numpy().mean():.2f} points")
    print(f"   Category changed: {int(control['category_changed'].sum())}")


def flaw_table(changes: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for flaw, config in FLAWS.items():
        for severity in SEVERITIES:
            group = changes[(changes["flaw"] == flaw) & (changes["severity"] == severity)]
            if group.empty:
                continue
            primary = config["targets"][0]
            target_cols = [f"{e}_change" for e in config["targets"]]
            unchanged_cols = [f"{e}_change" for e in config["unchanged"]]
            rows.append({
                "flaw": flaw,
                "severity": severity,
                "copies": len(group),
                "primary_target": primary,
                "hit_rate": (group[f"{primary}_change"] <= HIT_THRESHOLD).mean(),
                "primary_change": group[f"{primary}_change"].mean(),
                "all_targets_change": group[target_cols].to_numpy().mean(),
                "side_effects": group[unchanged_cols].abs().to_numpy().mean(),
                "reason_names_flaw": group.apply(reason_mentions_flaw, axis=1).mean(),
                "category_changed": int(group["category_changed"].sum()),
            })
    return pd.DataFrame(rows)


def print_flaws(table: pd.DataFrame) -> None:
    print("\n" + "=" * 70)
    print("3. RESULTS PER FLAW")
    print("   hit_rate: share of copies where the primary target dropped by 1+ point")
    print("   primary_change / all_targets_change: average change (negative = dropped)")
    print("   side_effects: average size of change in elements that should stay the same")
    print("   reason_names_flaw: share of copies where Qwen's reasons mention the flaw\n")
    shown = table.copy()
    for col in ["hit_rate", "reason_names_flaw"]:
        shown[col] = shown[col].map("{:.0%}".format)
    for col in ["primary_change", "all_targets_change"]:
        shown[col] = shown[col].map("{:+.2f}".format)
    shown["side_effects"] = shown["side_effects"].map("{:.2f}".format)
    print(shown.to_string(index=False))


def print_severity(table: pd.DataFrame) -> None:
    print("\n" + "=" * 70)
    print("4. MILD VS. STRONG (strong should drop the primary target more)")
    for flaw in FLAWS:
        sub = table[table["flaw"] == flaw].set_index("severity")
        if not {"mild", "strong"} <= set(sub.index):
            continue
        mild, strong = sub.loc["mild", "primary_change"], sub.loc["strong", "primary_change"]
        if strong >= 0:
            verdict = "NO DROP"
        elif strong < mild:
            verdict = "OK"
        else:
            verdict = "NOT SEPARATED"
        print(f"   {flaw:<18} mild {mild:+.2f}   strong {strong:+.2f}   {verdict}")


def main() -> None:
    scores = load_scores()
    changes = add_changes(scores)
    changes.to_csv(OUT_CSV, index=False)

    print_noise(scores)
    print_control(changes)
    flawed = changes[changes["flaw"].isin(FLAWS)]
    table = flaw_table(flawed)
    print_flaws(table)
    print_severity(table)
    print(f"\nWrote {OUT_CSV}")


if __name__ == "__main__":
    main()