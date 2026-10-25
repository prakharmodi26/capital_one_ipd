# /// script
# requires-python = ">=3.12"
# dependencies = ["pandas>=2.2", "pillow>=10.4", "numpy>=2.0", "opencv-python-headless>=4.10"]
# ///
"""Make edited copies whose correct label is known in advance.

Each copy of an on-brand photo breaks exactly one rule on purpose, so its truth
is "noncompliant" and we know which element should fail, with no model or
person labeling it. Bases:
  capone_do   Capital One's 15 Do photos (the default limits were fitted on
              these, so their results are reported separately)
  tile:<src>  the unseen on-brand photos from extract_tiles.py

Strengths were fixed before any results and are not tuned on them.

Outputs (in data/brand_eval/unseen/, which Git ignores):
  edits/<base>__<edit>.jpg   the edited copies
  manifest.csv               every unseen tile and edited copy, with truth and expected elements
  edits_contact.jpg          a few bases under every edit, for checking by eye

Run from the repo root:
  uv run scripts/brand_eval/make_violations.py
"""

import csv
import zlib
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

REPO_ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).parent
LABELS_CSV = HERE / "capone_labels.csv"
WORK_DIR = REPO_ROOT / "data" / "brand_eval"
UNSEEN_DIR = WORK_DIR / "unseen"
EDIT_DIR = UNSEEN_DIR / "edits"
MANIFEST_CSV = UNSEEN_DIR / "manifest.csv"

# edit -> element that should fail
EXPECTED = {
    "underexposed": "exposure",
    "teal_cast": "lighting",
    "harsh_contrast": "lighting",
    "oversaturated": "color",
    "heavy_blur": "sharpness",
    "doodle_overlay": "no_illustration_overlay",
    "fisheye": "perspective",
}


def rng_for(base: str, edit: str) -> np.random.Generator:
    return np.random.default_rng(zlib.crc32(f"{base}:{edit}".encode()))


def apply_edit(image: Image.Image, edit: str, rng: np.random.Generator) -> Image.Image:
    w, h = image.size
    rgb = np.asarray(image).astype(np.float32)
    if edit == "underexposed":
        return ImageEnhance.Brightness(image).enhance(0.45)
    if edit == "teal_cast":
        # Colored light like the Don't on page 7: red pulled down, blue-green pushed up.
        tinted = rgb * np.array([0.62, 1.0, 1.08]) * 0.85 + np.array([20, 140, 150]) * 0.15
        return Image.fromarray(np.clip(tinted, 0, 255).astype(np.uint8))
    if edit == "harsh_contrast":
        return ImageEnhance.Contrast(image).enhance(1.9)
    if edit == "oversaturated":
        return ImageEnhance.Color(image).enhance(2.2)
    if edit == "heavy_blur":
        return image.filter(ImageFilter.GaussianBlur(radius=w * 0.01))
    if edit == "doodle_overlay":
        # Bright drawn shapes with dark outlines, like the Don't on page 43.
        out = image.copy()
        draw = ImageDraw.Draw(out)
        stroke = max(3, w // 150)
        for _ in range(7):
            cx, cy = rng.uniform(0.1, 0.9) * w, rng.uniform(0.1, 0.9) * h
            size = rng.uniform(0.05, 0.11) * w
            spikes = [(cx + size * np.cos(a) * (1 if i % 2 else 0.45), cy + size * np.sin(a) * (1 if i % 2 else 0.45))
                      for i, a in enumerate(np.linspace(0, 2 * np.pi, 11)[:-1] + rng.uniform(0, 1))]
            draw.polygon(spikes, fill=(166, 216, 232), outline=(20, 20, 20), width=stroke)
        for _ in range(3):
            points = [(rng.uniform(0, 1) * w, rng.uniform(0, 1) * h) for _ in range(4)]
            draw.line(points, fill=(20, 20, 20), width=stroke, joint="curve")
        return out
    if edit == "fisheye":
        # Barrel distortion: the center swells and straight lines bow outward; corners stay put.
        k = 0.35
        ys, xs = np.indices((h, w), dtype=np.float32)
        nx, ny = (xs - w / 2) / (w / 2), (ys - h / 2) / (h / 2)
        r2 = (nx**2 + ny**2) / 2  # 1 at the corners
        scale = (1 + k * r2) / (1 + k)
        map_x = (nx * scale * (w / 2) + w / 2).astype(np.float32)
        map_y = (ny * scale * (h / 2) + h / 2).astype(np.float32)
        return Image.fromarray(cv2.remap(np.asarray(image), map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT))
    raise ValueError(edit)


def bases() -> list[dict]:
    labels = pd.read_csv(LABELS_CSV, dtype=str).fillna("")
    dos = labels[(labels["in_scope"] == "yes") & (labels["truth"] == "compliant")]
    found = [{"base": Path(f).stem, "base_source": "capone_do", "path": WORK_DIR / "images" / f"{Path(f).stem}.jpg"}
             for f in dos["file"]]
    tiles = pd.read_csv(UNSEEN_DIR / "tiles.csv")
    found += [{"base": t.stem, "base_source": f"tile:{t.source}", "path": REPO_ROOT / t.path} for t in tiles.itertuples()]
    return found


def main() -> None:
    EDIT_DIR.mkdir(parents=True, exist_ok=True)
    rows = []
    for b in bases():
        if b["base_source"].startswith("tile:"):  # unseen on-brand photo, unedited
            rows.append({"stem": b["base"], "path": b["path"].relative_to(REPO_ROOT).as_posix(), "base": b["base"],
                         "base_source": b["base_source"], "truth": "compliant", "edit": "none", "expected_elements": ""})
        image = Image.open(b["path"]).convert("RGB")
        for edit, element in EXPECTED.items():
            out = EDIT_DIR / f"{b['base']}__{edit}.jpg"
            apply_edit(image, edit, rng_for(b["base"], edit)).save(out, "JPEG", quality=92)
            rows.append({"stem": out.stem, "path": out.relative_to(REPO_ROOT).as_posix(), "base": b["base"],
                         "base_source": b["base_source"], "truth": "noncompliant", "edit": edit,
                         "expected_elements": element})
        print(f"{b['base_source']:24} {b['base']}")

    with MANIFEST_CSV.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    # Contact sheet: rows are edits, columns are a few bases.
    sample = ["il-std-ph-6", "il-std-ph-24", "lifestyle_2", "still_life_1", "environments_3", "brand_gallery_12"]
    cell = 200
    sheet = Image.new("RGB", ((len(sample) + 1) * cell, len(EXPECTED) * cell), "gray")
    draw = ImageDraw.Draw(sheet)
    for r, edit in enumerate(EXPECTED):
        draw.text((6, r * cell + cell // 2), edit, fill="yellow")
        for c, base in enumerate(sample, start=1):
            thumb = Image.open(EDIT_DIR / f"{base}__{edit}.jpg")
            thumb.thumbnail((cell - 6, cell - 6))
            sheet.paste(thumb, (c * cell + 3, r * cell + 3))
    sheet.save(UNSEEN_DIR / "edits_contact.jpg", quality=85)
    counts = pd.DataFrame(rows).groupby(["truth", "edit"]).size()
    print(f"\n{len(rows)} photos in {MANIFEST_CSV}\n{counts.to_string()}")


if __name__ == "__main__":
    main()
