# /// script
# requires-python = ">=3.12"
# dependencies = ["pandas>=2.2", "pillow>=10.0", "numpy>=1.26"]
# ///
"""Make flawed copies of the base photos for Experiment A.

For each photo in base_photos.csv, makes:
  - one copy per flaw and severity (see flaws.py), each with exactly one problem
  - an "original" copy (identical file) and a "resaved" copy (no visible change)

Outputs (in data/unsplash_work/, which Git ignores):
  variants/<variant_id>.jpg   every copy
  variants.csv                one row per copy: base photo, flaw, severity, strength
  variants.html               a review gallery; check it before scoring

Run from the repo root:
  uv run scripts/unsplash/make_variants.py
"""

import html
import shutil
import sys
import zlib
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image, ImageEnhance, ImageFilter

from flaws import FLAWS, SEVERITIES

REPO_ROOT = Path(__file__).resolve().parents[2]
WORK_DIR = REPO_ROOT / "data" / "unsplash_work"
IMAGE_DIR = WORK_DIR / "images"
BASE_CSV = WORK_DIR / "base_photos.csv"
VARIANT_DIR = WORK_DIR / "variants"
MANIFEST_CSV = WORK_DIR / "variants.csv"
REVIEW_HTML = WORK_DIR / "variants.html"

JPEG_QUALITY = 92


def apply_flaw(image: Image.Image, flaw: str, severity: str, strength: float, photo_id: str) -> Image.Image:
    width, height = image.size
    if flaw == "blur":
        return image.filter(ImageFilter.GaussianBlur(radius=strength * width / 1024))
    if flaw == "noise":
        # Seed from the photo ID so the same photo always gets the same grain.
        rng = np.random.default_rng(zlib.crc32(photo_id.encode()))
        pixels = np.asarray(image, dtype=np.float32)
        noisy = pixels + rng.normal(0, strength, pixels.shape)
        return Image.fromarray(np.clip(noisy, 0, 255).astype(np.uint8))
    if flaw in ("underexposed", "overexposed"):
        return ImageEnhance.Brightness(image).enhance(strength)
    if flaw == "washed_out_color":
        return ImageEnhance.Color(image).enhance(strength)
    if flaw == "bad_crop":
        if severity == "mild":  # cut from the left, pushing a centered subject to the edge
            return image.crop((int(width * strength), 0, width, height))
        # strong: keep only the top-left corner, cutting out most of a centered subject
        return image.crop((0, 0, int(width * strength), int(height * strength)))
    raise ValueError(f"unknown flaw: {flaw}")


def mean_saturation(image: Image.Image) -> float:
    return float(np.asarray(image.convert("HSV"))[..., 1].mean())


def make_all(base: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for photo in base.itertuples():
        source = IMAGE_DIR / f"{photo.photo_id}.jpg"
        if not source.exists():
            sys.exit(f"Missing image {source}. Run score_elements.py first.")
        image = Image.open(source).convert("RGB")

        if mean_saturation(image) < 25:
            print(f"Note: {photo.photo_id} is nearly black and white, so the color flaw may not show.")

        def add(variant_id: str, flaw: str, severity: str, strength) -> None:
            rows.append({
                "variant_id": variant_id,
                "photo_id": photo.photo_id,
                "category": photo.category,
                "flaw": flaw,
                "severity": severity,
                "strength": strength,
            })

        original_id = f"{photo.photo_id}__original"
        shutil.copyfile(source, VARIANT_DIR / f"{original_id}.jpg")
        add(original_id, "original", "none", None)

        resaved_id = f"{photo.photo_id}__resaved"
        image.save(VARIANT_DIR / f"{resaved_id}.jpg", quality=85)
        add(resaved_id, "resaved", "none", None)

        for flaw, config in FLAWS.items():
            for severity in SEVERITIES:
                strength = config["strength"][severity]
                variant_id = f"{photo.photo_id}__{flaw}_{severity}"
                flawed = apply_flaw(image, flaw, severity, strength, photo.photo_id)
                flawed.save(VARIANT_DIR / f"{variant_id}.jpg", quality=JPEG_QUALITY)
                add(variant_id, flaw, severity, strength)
    return pd.DataFrame(rows)


def write_review(manifest: pd.DataFrame) -> None:
    sections = []
    for photo_id, group in manifest.groupby("photo_id", sort=False):
        cards = "".join(
            f"""<figure><img src="variants/{html.escape(r.variant_id)}.jpg" loading="lazy">
            <figcaption>{html.escape(r.flaw.replace('_', ' '))}
            {'' if r.severity == 'none' else f'<b>{r.severity}</b>'}</figcaption></figure>"""
            for r in group.itertuples()
        )
        category = group["category"].iloc[0].replace("_", " ")
        sections.append(f"<h2>{html.escape(photo_id)} &middot; {category}</h2><div class='grid'>{cards}</div>")

    page = f"""<!doctype html>
<html><head><meta charset="utf-8"><title>Experiment A variants</title>
<style>
  :root {{ --bg: #fff; --fg: #1a1a1a; --card: #f4f4f4; }}
  @media (prefers-color-scheme: dark) {{ :root {{ --bg: #161616; --fg: #eee; --card: #242424; }} }}
  body {{ font-family: system-ui, sans-serif; background: var(--bg); color: var(--fg); margin: 2rem; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: .75rem; }}
  figure {{ margin: 0; background: var(--card); padding: .5rem; border-radius: 6px; }}
  img {{ width: 100%; height: 160px; object-fit: contain; background: #000; border-radius: 4px; }}
  figcaption {{ font-size: .85rem; margin-top: .35rem; }}
</style></head><body>
<h1>Experiment A variants</h1>
<p>Check that each <b>mild</b> copy looks borderline and each <b>strong</b> copy looks clearly broken.
Change the strengths in scripts/unsplash/flaws.py and run make_variants.py again if not.</p>
{''.join(sections)}
</body></html>"""
    REVIEW_HTML.write_text(page, encoding="utf-8")


def main() -> None:
    if not BASE_CSV.exists():
        sys.exit("Run scripts/unsplash/select_base_photos.py first.")
    base = pd.read_csv(BASE_CSV)

    # Start clean so changed strengths never mix with old copies.
    if VARIANT_DIR.exists():
        shutil.rmtree(VARIANT_DIR)
    VARIANT_DIR.mkdir(parents=True)

    manifest = make_all(base)
    manifest.to_csv(MANIFEST_CSV, index=False)
    write_review(manifest)

    print(f"\nBase photos: {len(base)}")
    print(f"Copies made: {len(manifest)}")
    print(manifest.groupby(["flaw", "severity"]).size().to_string())
    print(f"\nWrote {MANIFEST_CSV}")
    print(f"Review the copies: start {REVIEW_HTML.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()