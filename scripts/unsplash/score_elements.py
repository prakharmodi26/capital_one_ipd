# /// script
# requires-python = ">=3.12"
# dependencies = ["openai>=1.40", "python-dotenv>=1.0", "pandas>=2.2", "pydantic>=2.7", "httpx>=0.27"]
# ///
"""Ask Qwen to score sample Unsplash photos on 10 visual elements.

For each photo, Qwen picks a category (people, still_life, landscape, other)
and gives each element a 1-5 score with a one-sentence reason.

Needs:
  data/unsplash_work/photo_categories.csv  (from filter_candidates.py)
  .env at the repo root with QWEN_BASE_URL, QWEN_API_KEY, QWEN_MODEL

Outputs (in data/unsplash_work/, which Git ignores):
  images/<photo_id>.jpg     downloaded photos, reused on later runs
  element_scores.jsonl      one result per photo; photos already here are skipped
  element_scores.csv        flat table of scores for easy viewing

Run from the repo root:
  uv run scripts/unsplash/score_elements.py

To also score extra photos where a person is likely the main subject
(added on top of the original 50, and skipped on later runs once scored):
  uv run scripts/unsplash/score_elements.py --extra-people 20
"""

import argparse
import base64
import json
import os
import re
import sys
from pathlib import Path
from typing import Literal

import httpx
import pandas as pd
from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, Field, ValidationError

REPO_ROOT = Path(__file__).resolve().parents[2]
WORK_DIR = REPO_ROOT / "data" / "unsplash_work"
IMAGE_DIR = WORK_DIR / "images"
CATEGORIES_CSV = WORK_DIR / "photo_categories.csv"
RESULTS_JSONL = WORK_DIR / "element_scores.jsonl"
RESULTS_CSV = WORK_DIR / "element_scores.csv"

SAMPLE_SIZE = 50
RANDOM_SEED = 42
IMAGE_WIDTH = 1024  # Unsplash resizes on request, so we never download full originals
MAX_ATTEMPTS = 2  # retry once if Qwen's reply isn't valid JSON

# Extra people photos: the description must name a person, include a cue that the
# person is prominent (wearing, holding, face...), and avoid scenery words, since
# the keyword tags often mark a tiny person in a landscape as "people".
EXTRA_PEOPLE_SEED = 7
PERSON_WORDS = [
    "man", "men", "woman", "women", "person", "people", "girl", "girls", "boy",
    "boys", "child", "children", "kid", "kids", "couple", "family", "lady", "guy", "baby",
]
CLOSE_UP_WORDS = [
    "face", "portrait", "wearing", "holding", "sitting", "smiling", "selfie",
    "close-up", "closeup", "hand", "hands", "hair",
]
SCENERY_WORDS = [
    "mountain", "mountains", "beach", "sea", "seashore", "shore", "ocean", "field",
    "forest", "sky", "lake", "river", "cliff", "desert", "silhouette", "snow",
    "sunset", "sunrise", "road", "landscape", "hill", "hills", "aerial", "waterfall",
    "waterfalls", "valley", "island", "horizon", "tree", "trees", "rock", "rocks",
    "building", "buildings", "city", "street", "bridge",
]

# Photos are sampled evenly from these groups (based on our keyword filter) so
# the test covers all three study categories. Qwen still decides the final category.
SAMPLE_GROUPS = {
    "people": ["people"],
    "landscape": ["nature"],
    "still_life": ["food", "interior", "abstract", "lifestyle"],
}

ELEMENTS = {
    "subject": "Is there a clear, interesting main subject that holds attention?",
    "quality_of_light": "How pleasing is the light (soft or harsh, warm or flat, flattering or not)?",
    "impact": "How strong is the overall first impression or emotional punch?",
    "sharpness": "Are the important parts in focus and detailed, without unwanted blur or noise?",
    "sense_of_moment": "Does it capture a decisive or fleeting moment that tells a story?",
    "composition": "Is the arrangement balanced and well framed, with nothing distracting?",
    "direction_of_light": "Does the light come from a direction that shapes the subject well?",
    "contrast_brightness": "Is the exposure and tonal range good, without blown highlights or crushed shadows?",
    "color": "Are the colors pleasing, harmonious, and natural or intentional?",
    "depth_of_field": "Does the amount in focus suit the photo and separate the subject well?",
}


class ElementScore(BaseModel):
    score: int = Field(ge=1, le=5)
    reason: str


class PhotoJudgment(BaseModel):
    category: Literal["people", "still_life", "landscape", "other"]
    elements: dict[str, ElementScore]

    def missing_elements(self) -> list[str]:
        return [name for name in ELEMENTS if name not in self.elements]


def build_prompt() -> str:
    element_lines = "\n".join(f'- "{name}": {question}' for name, question in ELEMENTS.items())
    example = {name: {"score": 3, "reason": "One sentence."} for name in list(ELEMENTS)[:2]}
    return f"""You are judging the visual quality of a photograph.

First, choose its category:
- "people": a person or people are the main subject
- "still_life": arranged objects, products, food, or interior details are the main subject
- "landscape": outdoor scenery is the main subject
- "other": none of the above fits (for example, animals or architecture)

Then score each of these 10 elements from 1 to 5, where 1 = poor, 3 = adequate, 5 = excellent:
{element_lines}

Give one short sentence explaining each score, based only on what you can see.

Reply with JSON only, no other text, in this shape (include all 10 elements):
{{"category": "people", "elements": {json.dumps(example)[:-1]}, ...}}}}"""


def load_client() -> tuple[OpenAI, str]:
    load_dotenv(REPO_ROOT / ".env")
    missing = [n for n in ["QWEN_BASE_URL", "QWEN_API_KEY", "QWEN_MODEL"] if not os.getenv(n)]
    if missing:
        sys.exit(f"Missing in .env: {', '.join(missing)}")
    client = OpenAI(
        base_url=os.environ["QWEN_BASE_URL"], api_key=os.environ["QWEN_API_KEY"], timeout=120
    )
    return client, os.environ["QWEN_MODEL"]


def load_categories() -> pd.DataFrame:
    if not CATEGORIES_CSV.exists():
        sys.exit("Run scripts/unsplash/filter_candidates.py first.")
    return pd.read_csv(CATEGORIES_CSV)


def sample_photos(photos: pd.DataFrame) -> pd.DataFrame:
    per_group = SAMPLE_SIZE // len(SAMPLE_GROUPS)
    picked = []
    used_ids: set[str] = set()
    for group, columns in SAMPLE_GROUPS.items():
        # Prefer photos whose primary category is in the group, so groups don't overlap.
        pool = photos[photos["primary_category"].isin(columns) & ~photos["photo_id"].isin(used_ids)]
        chosen = pool.sample(min(per_group, len(pool)), random_state=RANDOM_SEED)
        chosen = chosen.assign(sample_group=group)
        picked.append(chosen)
        used_ids.update(chosen["photo_id"])

    sample = pd.concat(picked)
    # Top up to SAMPLE_SIZE from the people group if the division left a remainder.
    shortfall = SAMPLE_SIZE - len(sample)
    if shortfall > 0:
        extra = photos[(photos["primary_category"] == "people") & ~photos["photo_id"].isin(used_ids)]
        sample = pd.concat(
            [sample, extra.sample(shortfall, random_state=RANDOM_SEED).assign(sample_group="people")]
        )
    return sample.reset_index(drop=True)


def word_pattern(words: list[str]) -> re.Pattern:
    return re.compile(r"\b(?:" + "|".join(re.escape(w) for w in words) + r")\b")


def sample_extra_people(photos: pd.DataFrame, count: int, used_ids: set[str]) -> pd.DataFrame:
    descriptions = photos["ai_description"].fillna("").str.lower()
    pool = photos[
        photos["people"]
        & descriptions.str.contains(word_pattern(PERSON_WORDS))
        & descriptions.str.contains(word_pattern(CLOSE_UP_WORDS))
        & ~descriptions.str.contains(word_pattern(SCENERY_WORDS))
        & ~photos["photo_id"].isin(used_ids)
    ]
    # Shuffle once with a fixed seed, then take the first `count`, so asking for
    # more later keeps the photos already picked.
    shuffled = pool.sample(frac=1, random_state=EXTRA_PEOPLE_SEED)
    print(f"Extra people pool: {len(pool)} photos, taking {min(count, len(pool))}")
    return shuffled.head(count).assign(sample_group="people_extra")


def download_image(photo_id: str, image_url: str) -> bytes:
    path = IMAGE_DIR / f"{photo_id}.jpg"
    if path.exists():
        return path.read_bytes()
    response = httpx.get(
        image_url,
        params={"w": IMAGE_WIDTH, "fm": "jpg", "q": 80},
        timeout=60,
        follow_redirects=True,
    )
    response.raise_for_status()
    path.write_bytes(response.content)
    return response.content


def parse_reply(text: str) -> PhotoJudgment:
    # Qwen sometimes wraps JSON in ```json fences or adds a sentence; keep only the object.
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON object in reply")
    judgment = PhotoJudgment.model_validate(json.loads(text[start : end + 1]))
    if missing := judgment.missing_elements():
        raise ValueError(f"missing elements: {', '.join(missing)}")
    return judgment


def judge_photo(client: OpenAI, model: str, prompt: str, image_bytes: bytes) -> PhotoJudgment:
    image_b64 = base64.b64encode(image_bytes).decode()
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}},
                {"type": "text", "text": prompt},
            ],
        }
    ]
    last_error: Exception | None = None
    for _ in range(MAX_ATTEMPTS):
        response = client.chat.completions.create(
            model=model, messages=messages, temperature=0, max_tokens=1500
        )
        try:
            return parse_reply(response.choices[0].message.content or "")
        except (ValueError, json.JSONDecodeError, ValidationError) as error:
            last_error = error
    raise ValueError(f"invalid reply after {MAX_ATTEMPTS} attempts: {last_error}")


def already_done() -> set[str]:
    if not RESULTS_JSONL.exists():
        return set()
    with RESULTS_JSONL.open(encoding="utf-8") as f:
        return {json.loads(line)["photo_id"] for line in f if line.strip()}


def write_csv_and_summary() -> None:
    with RESULTS_JSONL.open(encoding="utf-8") as f:
        records = [json.loads(line) for line in f if line.strip()]

    rows = []
    for r in records:
        row = {k: r[k] for k in ["photo_id", "sample_group", "category", "ai_description", "photo_url"]}
        for name in ELEMENTS:
            row[name] = r["elements"][name]["score"]
            row[f"{name}_reason"] = r["elements"][name]["reason"]
        rows.append(row)
    table = pd.DataFrame(rows)
    table.to_csv(RESULTS_CSV, index=False)

    print(f"\nScored photos: {len(table)}")
    print("\nQwen's category vs. our sample group:")
    print(pd.crosstab(table["sample_group"], table["category"]).to_string())
    print("\nMean score per element, by Qwen's category:")
    print(table.groupby("category")[list(ELEMENTS)].mean().round(2).T.to_string())
    print(f"\nWrote {RESULTS_CSV}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--extra-people", type=int, default=0,
        help="also score this many extra photos where a person is likely the main subject",
    )
    args = parser.parse_args()

    IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    client, model = load_client()
    prompt = build_prompt()

    photos = load_categories()
    sample = sample_photos(photos)
    if args.extra_people > 0:
        extras = sample_extra_people(photos, args.extra_people, set(sample["photo_id"]))
        sample = pd.concat([sample, extras], ignore_index=True)
    done = already_done()
    todo = sample[~sample["photo_id"].isin(done)]
    print(f"Sample: {len(sample)} photos, {len(done & set(sample['photo_id']))} already scored, {len(todo)} to go")

    failures = 0
    with RESULTS_JSONL.open("a", encoding="utf-8") as out:
        for i, photo in enumerate(todo.itertuples(), start=1):
            print(f"[{i}/{len(todo)}] {photo.photo_id} ({photo.sample_group}) ... ", end="", flush=True)
            try:
                image_bytes = download_image(photo.photo_id, photo.photo_image_url)
                judgment = judge_photo(client, model, prompt, image_bytes)
            except Exception as error:  # keep going; failed photos are retried on the next run
                failures += 1
                print(f"failed: {error}")
                continue

            record = {
                "photo_id": photo.photo_id,
                "sample_group": photo.sample_group,
                "photo_url": photo.photo_url,
                "ai_description": photo.ai_description,
                **judgment.model_dump(),
            }
            out.write(json.dumps(record) + "\n")
            out.flush()
            print(judgment.category)

    if failures:
        print(f"\n{failures} photo(s) failed. Run the script again to retry them.")
    if RESULTS_JSONL.exists():
        write_csv_and_summary()


if __name__ == "__main__":
    main()