# /// script
# requires-python = ">=3.12"
# dependencies = [
#   "openai>=1.40", "python-dotenv>=1.0", "pandas>=2.2", "pydantic>=2.7", "httpx>=0.27",
#   "numpy>=2.0", "pillow>=10.4", "opencv-python-headless>=4.10", "scikit-image>=0.24",
# ]
# ///
"""Phase 3: run the full pipeline on the Capital One test photos.

For each photo: measure it with code (measure.py), then make one Qwen call with
the brand guideline, the measurements as labeled context, and a JSON schema.
The reply is validated, and repaired up to two times if invalid. This script
stores Qwen's raw judgments; report.py applies the cross-checks and verdict
rules, so rule variants need no new Qwen calls.

Photo sets:
  main     the cleaned photos from prepare_images.py (truth = Capital One's label)
  smudge   the original fixtures that carry a painted-out badge smudge; a
           development check only, off by default and left out of reports
  unseen   on-brand photos from extract_tiles.py and edited copies from
           make_violations.py (truth from data/brand_eval/unseen/manifest.csv)

Results already stored for the same photo, repeat, guideline version and
prompt version are skipped, so you can stop and rerun.

Outputs (in data/brand_eval/, which Git ignores):
  pipeline_results.jsonl    one record per photo, set and repeat

Run from the repo root:
  uv run scripts/brand_eval/run_eval.py --dry-run            # print one prompt, no Qwen calls
  uv run scripts/brand_eval/run_eval.py --limit 2 --repeats 1
  uv run scripts/brand_eval/run_eval.py --repeats 3
"""

import argparse
import base64
import io
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Literal

import pandas as pd
from PIL import Image
from pydantic import BaseModel, ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "unsplash"))
from score_elements import load_client  # noqa: E402

import guideline as guideline_md  # noqa: E402
from measure import DEFINITIONS, ai_metadata, load, measure, photo_basics  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).parent
LABELS_CSV = HERE / "capone_labels.csv"
GUIDELINE_MD = HERE / "guidelines" / "capital_one.md"
FIXTURE_DIR = REPO_ROOT / "docs" / "research" / "fixtures" / "photography-guidelines" / "images"
WORK_DIR = REPO_ROOT / "data" / "brand_eval"
IMAGE_DIR = WORK_DIR / "images"
RESULTS_JSONL = WORK_DIR / "pipeline_results.jsonl"
MANIFEST_CSV = WORK_DIR / "unseen" / "manifest.csv"

PROMPT_VERSION = "v2"  # v2: tolerance label renamed so it is not copied as a status
MAX_REPAIRS = 2  # retries after the first reply, as in docs/AI_INTEGRATION.md


class ElementJudgment(BaseModel):
    id: str
    status: Literal["pass", "fail", "unclear"]
    evidence: str


class Analysis(BaseModel):
    photo_type: str
    elements: list[ElementJudgment]
    text_present: bool
    watermark_present: bool
    mood_words: list[str]


def photo_jobs(labels: pd.DataFrame, sets: list[str]) -> list[dict]:
    jobs = []
    for row in labels.itertuples():
        stem = Path(row.file).stem
        if "main" in sets:
            jobs.append({"set": "main", "stem": stem, "path": IMAGE_DIR / f"{stem}.jpg", "metadata_path": FIXTURE_DIR / row.file})
        if "smudge" in sets and row.smudged == "yes":
            jobs.append({"set": "smudge", "stem": stem, "path": FIXTURE_DIR / row.file, "metadata_path": FIXTURE_DIR / row.file})
    if "unseen" in sets:
        for row in pd.read_csv(MANIFEST_CSV).itertuples():
            path = REPO_ROOT / row.path
            jobs.append({"set": "unseen", "stem": row.stem, "path": path, "metadata_path": path})
    return jobs


def jpeg_bytes(path: Path) -> bytes:
    if path.suffix.lower() in (".jpg", ".jpeg"):
        return path.read_bytes()
    buffer = io.BytesIO()
    Image.open(path).convert("RGB").save(buffer, "JPEG", quality=92)
    return buffer.getvalue()


def parse_reply(text: str, expected_ids: list[str]) -> Analysis:
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON object in the reply")
    analysis = Analysis.model_validate(json.loads(text[start : end + 1]))
    ids = [e.id for e in analysis.elements]
    missing, extra = set(expected_ids) - set(ids), set(ids) - set(expected_ids)
    if missing or extra or len(ids) != len(set(ids)):
        raise ValueError(f"element ids must be exactly {expected_ids}; missing {sorted(missing)}, unexpected {sorted(extra)}")
    return analysis


def analyze(client, model: str, prompt: str, image: bytes, expected_ids: list[str]) -> tuple[Analysis, int]:
    image_url = "data:image/jpeg;base64," + base64.b64encode(image).decode()
    messages = [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": image_url}},
                                             {"type": "text", "text": prompt}]}]
    last_error = None
    for attempt in range(1 + MAX_REPAIRS):
        reply = client.chat.completions.create(model=model, messages=messages, temperature=0, max_tokens=2500)
        text = reply.choices[0].message.content or ""
        try:
            return parse_reply(text, expected_ids), attempt + 1
        except (ValueError, json.JSONDecodeError, ValidationError) as error:
            last_error = error
            # Repair request with safe feedback: our own validation message, not the model's text.
            messages = messages[:1] + [
                {"role": "assistant", "content": text[:4000]},
                {"role": "user", "content": f"That reply was not valid: {str(error)[:300]}. Reply again with JSON only, in the requested shape."},
            ]
    raise ValueError(f"no valid reply after {1 + MAX_REPAIRS} attempts: {last_error}")


def done_keys(prompt_sha: str) -> set[tuple]:
    if not RESULTS_JSONL.exists():
        return set()
    with RESULTS_JSONL.open(encoding="utf-8") as f:
        records = [json.loads(line) for line in f if line.strip()]
    return {(r["set"], r["stem"], r["repeat"]) for r in records
            if r.get("prompt_sha") == prompt_sha and r["prompt_version"] == PROMPT_VERSION}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--workers", type=int, default=4, help="parallel Qwen calls")
    parser.add_argument("--sets", default="main,unseen", help="comma-separated: main, unseen, smudge (not reported)")
    parser.add_argument("--limit", type=int, default=0, help="only the first N photos of each set (for a quick check)")
    parser.add_argument("--dry-run", action="store_true", help="print the prompt for the first photo and stop")
    args = parser.parse_args()

    guideline = guideline_md.load(GUIDELINE_MD)
    expected_ids = [e.id for e in guideline.elements]
    labels = pd.read_csv(LABELS_CSV, dtype=str).fillna("")
    labels = labels[labels["in_scope"] == "yes"]
    jobs = photo_jobs(labels, args.sets.split(","))
    if args.limit:
        jobs = [job for s in args.sets.split(",") for job in [j for j in jobs if j["set"] == s][: args.limit]]

    if args.dry_run:
        job = jobs[0]
        numbers = measure(load(job["path"]))
        print(f"Guideline {guideline.brand} v{guideline.version} ({guideline.sha256}), {len(expected_ids)} elements")
        print(f"Photo: {job['set']} {job['stem']}\n")
        print(guideline_md.render_prompt(guideline, numbers, DEFINITIONS))
        return

    WORK_DIR.mkdir(parents=True, exist_ok=True)
    client, model = load_client()
    done = done_keys(guideline.prompt_sha)
    todo = [(job, rep) for rep in range(1, args.repeats + 1) for job in jobs
            if (job["set"], job["stem"], rep) not in done]
    print(f"Guideline v{guideline.version} (prompt text {guideline.prompt_sha}), prompt {PROMPT_VERSION}: "
          f"{len(todo)} calls to go, {len(done)} already stored")
    lock = threading.Lock()

    def one(job: dict, rep: int) -> str:
        numbers = measure(load(job["path"]))
        basics = photo_basics(job["path"])
        prompt = guideline_md.render_prompt(guideline, numbers, DEFINITIONS)
        analysis, attempts = analyze(client, model, prompt, jpeg_bytes(job["path"]), expected_ids)
        record = {
            "set": job["set"], "stem": job["stem"], "repeat": rep,
            "guideline_version": guideline.version, "guideline_sha": guideline.sha256, "prompt_sha": guideline.prompt_sha,
            "prompt_version": PROMPT_VERSION, "model": model, "attempts": attempts,
            "basics": basics, "measurements": numbers, "ai_metadata": ai_metadata(job["metadata_path"]),
            **analysis.model_dump(),
        }
        with lock, RESULTS_JSONL.open("a", encoding="utf-8") as out:
            out.write(json.dumps(record) + "\n")
        failed = [e.id for e in analysis.elements if e.status == "fail"]
        return f"fails: {', '.join(failed) or 'none'}" + (f" (after {attempts} attempts)" if attempts > 1 else "")

    failures = 0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(one, job, rep): (job, rep) for job, rep in todo}
        for i, future in enumerate(as_completed(futures), start=1):
            job, rep = futures[future]
            try:
                print(f"[{i}/{len(todo)}] {job['set']:6} {job['stem']:30} r{rep} {future.result()}")
            except Exception as error:  # keep going; failed ones are retried on the next run
                failures += 1
                print(f"[{i}/{len(todo)}] {job['set']:6} {job['stem']:30} r{rep} failed: {error}")
    if failures:
        print(f"\n{failures} failed. Run again to retry them.")
    print(f"\nResults in {RESULTS_JSONL}\nNext: uv run scripts/brand_eval/report.py")


if __name__ == "__main__":
    main()
