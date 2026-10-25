# /// script
# requires-python = ">=3.12"
# dependencies = ["pypdf>=5.0", "pillow>=10.4", "numpy>=2.0", "opencv-python-headless>=4.10"]
# ///
"""Cut Capital One's on-brand photo grids into single photos for unseen testing.

The photography page shows grids of photos that Capital One presents as
on-brand: the photo-type examples (lifestyle, portraiture, still life,
environments, products), the personal-identity examples, and the Brand Image
Gallery. None of them were used to fit anything, so they test the pipeline on
photos it has not seen. Each grid is split along rows and columns that are
entirely gutter color (black, or white for the gallery).

Skipped: the live-events grid (the guide exempts live events from the rules),
the shapes examples (they include a Don't layout), the texture grid (layouts
with text), and the ad layouts among the product examples (EXCLUDE).

Outputs (in data/brand_eval/unseen/, which Git ignores):
  tiles/<source>_<n>.jpg    one file per photo
  tiles.csv                 source, size and file of each tile
  tiles_contact.jpg         every tile with its name, for checking by eye

Run from the repo root:
  uv run scripts/brand_eval/extract_tiles.py --pdf "%USERPROFILE%/Downloads/capone_photobrandstandards.pdf"
"""

import argparse
import csv
import io
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from pypdf import PdfReader

from prepare_images import page_photo

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_DIR = REPO_ROOT / "docs" / "research" / "fixtures" / "photography-guidelines" / "images"
OUT_DIR = REPO_ROOT / "data" / "brand_eval" / "unseen"
TILE_DIR = OUT_DIR / "tiles"

# source name -> (fixture file name, or PDF page number when the PDF copy is larger; gutter color)
BLACK, WHITE = (0, 0, 0), (255, 255, 255)
SOURCES = {
    "lifestyle": ("il-std-ph-1-1.png", BLACK),
    "portraiture": ("il-std-ph-2.png", BLACK),
    "still_life": ("il-std-ph-3.png", BLACK),
    "environments": ("il-std-ph-Environments.png", BLACK),
    "products": ("il-std-ph-5.png", BLACK),
    "personal_identity": ("il-std-ph-36.png", BLACK),
    "brand_gallery": (44, WHITE),  # the fixture is only 704 px wide
}
# Tiles that are ad layouts with text rather than photos (checked on the contact sheet).
EXCLUDE = {"products_1", "products_2", "products_3", "products_7"}

GUTTER_SHARE = 0.95  # a row or column counts as gutter if this share of it is gutter color (a thin strip may cross it)
MIN_SIDE = 150  # ignore slivers and caption text


def gutter_mask(rgb: np.ndarray, gutter: tuple[int, int, int]) -> np.ndarray:
    """Pixels close to the grid's gutter color."""
    return np.abs(rgb.astype(int) - np.array(gutter)).max(axis=2) <= 14


def runs(is_content: np.ndarray) -> list[tuple[int, int]]:
    """Start and end of each run of True values."""
    edges = np.diff(np.concatenate([[0], is_content.astype(int), [0]]))
    return list(zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)))


def xy_cut(mask: np.ndarray, box: tuple[int, int, int, int]) -> list[tuple[int, int, int, int]]:
    """Split a box along full gutter rows, then full gutter columns, recursively."""
    x0, y0, x1, y1 = box
    sub = mask[y0:y1, x0:x1]
    for axis in (1, 0):  # rows first, then columns
        content = sub.mean(axis=axis) < GUTTER_SHARE
        pieces = runs(content)
        if len(pieces) > 1 or (pieces and (pieces[0][0] > 0 or pieces[0][1] < len(content))):
            boxes = []
            for start, end in pieces:
                child = (x0, y0 + start, x1, y0 + end) if axis == 1 else (x0 + start, y0, x0 + end, y1)
                boxes += xy_cut(mask, child)
            return boxes
    return [box]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pdf", required=True, type=Path, help="Capital One photography PDF from the brand portal")
    args = parser.parse_args()

    TILE_DIR.mkdir(parents=True, exist_ok=True)
    reader = PdfReader(io.BytesIO(args.pdf.read_bytes()))
    rows, thumbs = [], []
    for source, (origin, gutter) in SOURCES.items():
        image = page_photo(reader, origin) if isinstance(origin, int) else Image.open(FIXTURE_DIR / origin).convert("RGB")
        rgb = np.asarray(image)
        boxes = [b for b in xy_cut(gutter_mask(rgb, gutter), (0, 0, image.width, image.height))
                 if b[2] - b[0] >= MIN_SIDE and b[3] - b[1] >= MIN_SIDE]
        boxes.sort(key=lambda b: (round(b[1] / 50), b[0]))  # reading order
        for n, box in enumerate(boxes, start=1):
            name = f"{source}_{n}"
            tile = image.crop(box)
            thumbs.append((name, name in EXCLUDE, tile.copy()))
            if name in EXCLUDE:
                continue
            path = TILE_DIR / f"{name}.jpg"
            tile.save(path, "JPEG", quality=92)
            rows.append({"stem": name, "source": source, "origin": origin, "width": tile.width,
                         "height": tile.height, "path": path.relative_to(REPO_ROOT).as_posix()})
        print(f"{source:18} {len(boxes)} tiles from {origin}")

    with (OUT_DIR / "tiles.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    cell, cols = 220, 8
    sheet = Image.new("RGB", (cols * cell, -(-len(thumbs) // cols) * (cell + 16)), "gray")
    draw = ImageDraw.Draw(sheet)
    for i, (name, excluded, tile) in enumerate(thumbs):
        tile.thumbnail((cell - 8, cell - 8))
        x, y = (i % cols) * cell, (i // cols) * (cell + 16)
        sheet.paste(tile, (x + 4, y + 16))
        draw.text((x + 4, y + 2), name + (" (excluded)" if excluded else ""), fill="red" if excluded else "yellow")
    sheet.save(OUT_DIR / "tiles_contact.jpg", quality=85)
    print(f"\nWrote {len(rows)} tiles to {TILE_DIR}; check {OUT_DIR / 'tiles_contact.jpg'}")


if __name__ == "__main__":
    main()
