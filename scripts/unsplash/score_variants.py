# /// script
# requires-python = ">=3.12"
# dependencies = ["openai>=1.40", "python-dotenv>=1.0", "pandas>=2.2", "pydantic>=2.7", "httpx>=0.27"]
# ///
"""Have Qwen score every copy from make_variants.py (Experiment A).

Uses the same prompt and checks as score_elements.py. Qwen sees each copy on
its own, with no hint that it was changed.

Copies already scored at the same strength are skipped, so you can stop and
rerun. If you change a strength in flaws.py and remake the copies, the changed
copies are scored again.

Output (in data/unsplash_work/, which Git ignores):
  variant_scores_v1.jsonl   one result per copy

Run from the repo root:
  uv run scripts/unsplash/score_variants.py
"""

import json
import math
import sys
from pathlib import Path

import pandas as pd

from score_elements import build_prompt, judge_photo, load_client

REPO_ROOT = Path(__file__).resolve().parents[2]
WORK_DIR = REPO_ROOT / "data" / "unsplash_work"
VARIANT_DIR = WORK_DIR / "variants"
MANIFEST_CSV = WORK_DIR / "variants.csv"
PROMPT_VERSION = "v1"  # the original prompt; Experiment B will add a v2
RESULTS_JSONL = WORK_DIR / f"variant_scores_{PROMPT_VERSION}.jsonl"


def strength_key(value) -> str:
    # Controls have no strength (NaN in the CSV); store them as "none".
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "none"
    return str(float(value))


def already_done() -> set[tuple[str, str]]:
    if not RESULTS_JSONL.exists():
        return set()
    with RESULTS_JSONL.open(encoding="utf-8") as f:
        records = [json.loads(line) for line in f if line.strip()]
    return {(r["variant_id"], r["strength"]) for r in records}


def main() -> None:
    if not MANIFEST_CSV.exists():
        sys.exit("Run scripts/unsplash/make_variants.py first.")
    manifest = pd.read_csv(MANIFEST_CSV)
    manifest["strength_key"] = manifest["strength"].map(strength_key)

    client, model = load_client()
    prompt = build_prompt()

    done = already_done()
    todo = manifest[
        [(v, s) not in done for v, s in zip(manifest["variant_id"], manifest["strength_key"])]
    ]
    print(f"Copies: {len(manifest)}, already scored: {len(manifest) - len(todo)}, to go: {len(todo)}")

    failures = 0
    with RESULTS_JSONL.open("a", encoding="utf-8") as out:
        for i, row in enumerate(todo.itertuples(), start=1):
            label = row.flaw if row.severity == "none" else f"{row.flaw} {row.severity}"
            print(f"[{i}/{len(todo)}] {row.photo_id} {label} ... ", end="", flush=True)
            try:
                image_bytes = (VARIANT_DIR / f"{row.variant_id}.jpg").read_bytes()
                judgment = judge_photo(client, model, prompt, image_bytes)
            except Exception as error:  # keep going; failed copies are retried on the next run
                failures += 1
                print(f"failed: {error}")
                continue

            record = {
                "variant_id": row.variant_id,
                "photo_id": row.photo_id,
                "flaw": row.flaw,
                "severity": row.severity,
                "strength": row.strength_key,
                "prompt_version": PROMPT_VERSION,
                **judgment.model_dump(),
            }
            out.write(json.dumps(record) + "\n")
            out.flush()
            scores = " ".join(f"{v['score']}" for v in record["elements"].values())
            print(f"{judgment.category} [{scores}]")

    if failures:
        print(f"\n{failures} copy(ies) failed. Run the script again to retry them.")
    print(f"\nResults in {RESULTS_JSONL}")
    print("Next: uv run scripts/unsplash/analyze_variants.py")


if __name__ == "__main__":
    main()