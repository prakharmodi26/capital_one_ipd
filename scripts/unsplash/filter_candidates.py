# /// script
# requires-python = ">=3.12"
# dependencies = ["pandas>=2.2"]
# ///
"""Narrow the Unsplash Lite dataset to photos worth testing with.

Each photo gets category labels from two sources:
  1. Trusted keyword tags from keywords.tsv000 (added by a human, or an AI
     tag with confidence >= MIN_AI_CONFIDENCE).
  2. Whole-word matches in the photo's ai_description.

Outputs (both in data/unsplash_work/, which Git ignores):
  photo_categories.csv  every photo with its category flags, for drawing a
                        broad mix of photo types later
  candidates.csv        only photos labeled people or lifestyle

Run from the repo root:
  uv run scripts/unsplash/filter_candidates.py
"""

import re
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data" / "unsplash"
OUT_DIR = REPO_ROOT / "data" / "unsplash_work"

MIN_AI_CONFIDENCE = 80

# Checked in this order. A photo's primary_category is the first one it matches.
CATEGORIES = {
    "people": [
        "person", "people", "human", "man", "men", "woman", "women", "girl",
        "girls", "boy", "boys", "child", "children", "kid", "kids", "baby",
        "face", "portrait", "family", "couple", "crowd", "friend", "friends",
        "smile", "smiling", "selfie", "lady", "guy", "teen", "teenager",
    ],
    "lifestyle": [
        "home", "kitchen", "living room", "bedroom", "office", "work",
        "working", "desk", "laptop", "computer", "phone", "smartphone",
        "coffee", "cafe", "restaurant", "meal", "breakfast", "lunch",
        "dinner", "cooking", "eating", "shopping", "store", "fitness", "gym",
        "exercise", "running", "yoga", "sport", "sports", "music", "reading",
        "book", "business", "technology",
    ],
    "food": ["food", "fruit", "dessert", "drink", "cake", "bread", "vegetable"],
    "interior": ["interior", "indoors", "room", "furniture", "chair", "table"],
    "urban": ["city", "urban", "building", "architecture", "street", "town", "downtown"],
    "vehicles": ["car", "vehicle", "transportation", "bicycle", "bike", "train", "boat", "airplane"],
    "animals": ["animal", "mammal", "pet", "dog", "cat", "bird", "wildlife", "horse"],
    "nature": [
        "nature", "landscape", "mountain", "forest", "sea", "ocean", "beach",
        "plant", "flower", "tree", "sky", "sunset", "lake", "river", "snow",
    ],
    "abstract": ["texture", "pattern", "abstract", "art", "background", "wallpaper"],
}

FOCUS_CATEGORIES = ["people", "lifestyle"]

PHOTO_COLUMNS = [
    "photo_id", "photo_url", "photo_image_url", "photo_width", "photo_height",
    "photo_aspect_ratio", "ai_description", "photo_description",
]


def load_photos() -> pd.DataFrame:
    photos = pd.read_csv(DATA_DIR / "photos.tsv000", sep="\t", usecols=PHOTO_COLUMNS)
    photos["ai_description"] = photos["ai_description"].fillna("")
    return photos


def load_trusted_tags() -> pd.DataFrame:
    keywords = pd.read_csv(
        DATA_DIR / "keywords.tsv000",
        sep="\t",
        usecols=["photo_id", "keyword", "ai_service_1_confidence", "suggested_by_user"],
        low_memory=False,
    )
    trusted = (keywords["suggested_by_user"] == "t") | (
        keywords["ai_service_1_confidence"] >= MIN_AI_CONFIDENCE
    )
    tags = keywords.loc[trusted, ["photo_id", "keyword"]].copy()
    tags["keyword"] = tags["keyword"].str.lower().str.strip()
    return tags


def word_pattern(words: list[str]) -> re.Pattern:
    # Whole words only, so "man" doesn't match "mantle".
    return re.compile(r"\b(?:" + "|".join(re.escape(w) for w in words) + r")\b")


def label_photos(photos: pd.DataFrame, tags: pd.DataFrame) -> pd.DataFrame:
    labeled = photos.copy()
    descriptions = labeled["ai_description"].str.lower()

    for category, words in CATEGORIES.items():
        tagged_ids = set(tags.loc[tags["keyword"].isin(words), "photo_id"])
        from_tags = labeled["photo_id"].isin(tagged_ids)
        from_description = descriptions.str.contains(word_pattern(words))
        labeled[category] = from_tags | from_description

    flags = labeled[list(CATEGORIES)]
    labeled["primary_category"] = flags.idxmax(axis=1).where(flags.any(axis=1), "other")
    labeled["focus"] = labeled[FOCUS_CATEGORIES].any(axis=1)
    return labeled


def print_summary(labeled: pd.DataFrame) -> None:
    print(f"Total photos: {len(labeled)}")
    print(f"People or lifestyle (candidates): {labeled['focus'].sum()}\n")

    print("Photos per category (a photo can be in several):")
    print(labeled[list(CATEGORIES)].sum().sort_values(ascending=False).to_string())

    print("\nPhotos per primary category:")
    print(labeled["primary_category"].value_counts().to_string())

    for category in FOCUS_CATEGORIES:
        sample = labeled.loc[labeled["primary_category"] == category, "ai_description"]
        print(f"\nSample '{category}' descriptions:")
        for text in sample.sample(min(8, len(sample)), random_state=0):
            print(f"  - {text}")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    labeled = label_photos(load_photos(), load_trusted_tags())

    labeled.to_csv(OUT_DIR / "photo_categories.csv", index=False)
    labeled[labeled["focus"]].to_csv(OUT_DIR / "candidates.csv", index=False)

    print_summary(labeled)
    print(f"\nWrote {OUT_DIR / 'photo_categories.csv'}")
    print(f"Wrote {OUT_DIR / 'candidates.csv'}")


if __name__ == "__main__":
    main()