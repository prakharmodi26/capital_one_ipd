# /// script
# requires-python = ">=3.12"
# dependencies = ["pypdf>=5.0", "pillow>=10.4", "numpy>=2.0", "opencv-python-headless>=4.10"]
# ///
"""Make clean test copies of the Capital One Do and Don't photos.

The fixture images in docs/research/fixtures/photography-guidelines/images had
their check and X badges painted out, which left a starburst smudge on 23 of 33
photos. Painting again cannot fix it, so we start from the brand-portal PDF,
where the photos are larger and the badge is small and intact, and crop the
badge off instead. Every photo gets the same treatment, so Do and Don't images
are handled alike.

Steps for each photo in capone_labels.csv:
  1. Take the largest image on its PDF page (the photo itself).
  2. Find the badge by its ring color (olive green or brick red) in the
     top-left corner. If that fails, use the badge box from a page with the
     same layout.
  3. Crop off the left or top edge, whichever removes less of the photo.
  4. For ph-10 only, erase the teaching grid lines drawn over the photo.
  5. Save a JPEG with the long side at most 1280 pixels.

Needs the PDF saved from the brand portal (not in the repo).

Outputs (in data/brand_eval/, which Git ignores):
  images/<file stem>.jpg    clean copies used for testing
  crops.csv                 badge box and crop applied to each photo

Run from the repo root:
  uv run scripts/brand_eval/prepare_images.py --pdf "%USERPROFILE%/Downloads/capone_photobrandstandards.pdf"
"""

import argparse
import csv
import io
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from pypdf import PdfReader

REPO_ROOT = Path(__file__).resolve().parents[2]
LABELS_CSV = Path(__file__).parent / "capone_labels.csv"
OUT_DIR = REPO_ROOT / "data" / "brand_eval"
IMAGE_DIR = OUT_DIR / "images"
CROPS_CSV = OUT_DIR / "crops.csv"

MAX_SIDE = 1280
CORNER = 0.3  # search for the badge in the top-left 30% of width and height
MARGIN = 0.006  # extra crop beyond the badge, as a share of the image width

# Pages where the ring color is not found reliably (the photo has similar
# colors near the badge). The box comes from a page with the same layout,
# as (x, y, width, height) in the page image's pixels.
FALLBACK_BOX = {
    17: (127, 102, 133, 134),  # same layout as pages 10-19
    23: (127, 103, 134, 133),  # same layout as pages 22-25
    41: (117, 103, 123, 125),  # same layout as page 37
}

# Photos with a teaching graphic drawn on top that is not part of the photo.
GRID_OVERLAY = {"il-std-ph-10.png"}


def page_photo(reader: PdfReader, page_number: int) -> Image.Image:
    images = [img.image.convert("RGB") for img in reader.pages[page_number - 1].images]
    return max(images, key=lambda im: im.width * im.height)  # skips the small portal header


def find_badge(rgb: np.ndarray) -> tuple[int, int, int, int] | None:
    h, w = rgb.shape[:2]
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV).astype(int)
    hue, sat, val = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    green = (hue >= 30) & (hue <= 45) & (sat > 120) & (val > 90) & (val < 200)
    red = ((hue <= 6) | (hue >= 172)) & (sat > 90) & (val > 140) & (val < 230)
    corner = np.zeros((h, w), bool)
    corner[: int(h * CORNER), : int(w * CORNER)] = True

    best = None
    for ring in (green, red):
        count, _, stats, _ = cv2.connectedComponentsWithStats((ring & corner).astype(np.uint8), connectivity=8)
        for x, y, bw, bh, area in stats[1:]:
            round_enough = abs(bw - bh) <= 0.25 * bw
            badge_sized = w * 0.025 <= bw <= w * 0.09
            ring_shaped = 0.1 < area / (bw * bh) < 0.6  # a ring and symbol, not a filled blob
            if round_enough and badge_sized and ring_shaped and (best is None or area > best[4]):
                best = (int(x), int(y), int(bw), int(bh), int(area))
    return best[:4] if best else None


def crop_badge(image: Image.Image, box: tuple[int, int, int, int]) -> tuple[Image.Image, int, int, str]:
    """Returns the cropped image, the pixels cut from the left and top, and a note."""
    x, y, bw, bh = box
    margin = round(image.width * MARGIN)
    left_cut, top_cut = x + bw + margin, y + bh + margin
    if left_cut / image.width <= top_cut / image.height:
        return image.crop((left_cut, 0, image.width, image.height)), left_cut, 0, f"left {left_cut}px"
    return image.crop((0, top_cut, image.width, image.height)), 0, top_cut, f"top {top_cut}px"


def line_band(profile: np.ndarray, expected: int, search: int) -> tuple[int, int] | None:
    """Find a grid line near its expected position, as a band of sharp peaks in the profile."""
    smooth = cv2.blur(profile.reshape(1, -1).astype(np.float32), (9, 1)).ravel()
    peaks = profile - smooth
    lo, hi = max(expected - search, 0), min(expected + search, len(profile))
    hits = np.flatnonzero(peaks[lo:hi] > 2.5 * peaks.std()) + lo
    return (int(hits.min()), int(hits.max())) if len(hits) else None


def remove_grid_lines(image: Image.Image, left_cut: int, top_cut: int, full_size: tuple[int, int]) -> tuple[Image.Image, str]:
    """Erase the 4x4 teaching grid drawn over the photo.

    The grid lines sit at the quarter positions of the uncropped photo. A line
    differs from its neighbors along its whole length, so it stands out when the
    high-pass difference is averaged along that direction.
    """
    rgb = np.asarray(image)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    highpass = np.abs(gray - cv2.blur(gray, (9, 9)))
    full_w, full_h = full_size
    search = round(full_w * 0.012)
    mask = np.zeros(gray.shape, np.uint8)
    found = {"x": [], "y": []}
    for k in (1, 2, 3):
        column = line_band(highpass.mean(axis=0), round(full_w * k / 4) - left_cut, search)
        if column:
            mask[:, max(column[0] - 3, 0) : column[1] + 4] = 255
            found["x"].append(column)
        row = line_band(highpass.mean(axis=1), round(full_h * k / 4) - top_cut, search)
        if row:
            mask[max(row[0] - 3, 0) : row[1] + 4, :] = 255
            found["y"].append(row)
    clean = cv2.inpaint(rgb, mask, 5, cv2.INPAINT_TELEA)
    # The grid also draws a frame around the photo; trim a thin border instead of painting it.
    border = max(4, round(image.width * 0.004))
    clean = clean[border:-border, border:-border]
    return Image.fromarray(clean), f"grid lines removed at x={found['x']} y={found['y']}, border {border}px"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pdf", required=True, type=Path, help="Capital One photography PDF from the brand portal")
    args = parser.parse_args()

    IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    reader = PdfReader(io.BytesIO(args.pdf.read_bytes()))
    with LABELS_CSV.open(encoding="utf-8") as f:
        labels = list(csv.DictReader(f))

    log = []
    for row in labels:
        page = int(row["pdf_page"])
        photo = page_photo(reader, page)
        box = find_badge(np.asarray(photo))
        source = "detected"
        if box is None or page in FALLBACK_BOX:
            box, source = FALLBACK_BOX[page], "fallback"
        cropped, left_cut, top_cut, cut = crop_badge(photo, box)
        note = ""
        if row["file"] in GRID_OVERLAY:
            cropped, note = remove_grid_lines(cropped, left_cut, top_cut, photo.size)
        cropped.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
        out = IMAGE_DIR / f"{Path(row['file']).stem}.jpg"
        cropped.save(out, "JPEG", quality=92)
        log.append({"file": row["file"], "pdf_page": page, "badge_box": box, "badge_source": source,
                    "cut": cut, "size": f"{cropped.width}x{cropped.height}", "note": note})
        print(f"p{page:02d} {row['file']:34} badge {source:8} cut {cut:12} -> {cropped.width}x{cropped.height} {note}")

    with CROPS_CSV.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(log[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(log)
    print(f"\nWrote {len(log)} images to {IMAGE_DIR}")


if __name__ == "__main__":
    main()
