"""Measure a photo with plain code, before any LLM call. No AI here.

Adapted from Sreeram's pipeline demo (branch experiment/pipeline-demo,
docs/research/experiments/pipeline-demo/measure.py). Changes:
  - adds a noise estimate, because grain raises the Laplacian sharpness score
    and would otherwise look like extra detail
  - adds the image size and an AI-provenance metadata check
  - drops the distance to brand colors (the guide gives no official palette)

Every measurement has a definition in DEFINITIONS, which is also shown to Qwen
so it knows what each number means.
"""

from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps
from skimage.color import rgb2lab

MAX_SIDE = 896  # resize so every photo is measured at the same size

DEFINITIONS = {
    "brightness": "mean lightness, 0 = black, 1 = white",
    "shadow_share": "share of pixels that are near black (lightness under 20 of 100)",
    "highlight_share": "share of pixels that are near white (lightness over 97 of 100)",
    "contrast": "spread between the darkest 5% and brightest 5% of pixels, 0 to 1",
    "sharpness": "variance of the Laplacian (edge strength); low means blurry, but grain also raises it",
    "noise_sigma": "estimated grain or sensor noise, in 0-255 pixel units; high means noisy",
    "clutter": "share of pixels on an edge; high means busy or cluttered",
    "colorfulness": "Hasler and Suesstrunk colorfulness; about 0 = gray, over 100 = very saturated",
}

# Words in XMP or C2PA metadata that state the image was made by generative AI.
# IPTC DigitalSourceType values; see docs/research/experiments/metadata-and-license-check.md.
AI_SOURCE_TYPES = [b"trainedAlgorithmicMedia", b"compositeWithTrainedAlgorithmicMedia"]


def load(path: Path) -> np.ndarray:
    """Open the photo, turn it upright, and make a smaller copy for measuring."""
    img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    return np.asarray(img)


def measure_light(rgb: np.ndarray) -> dict:
    lightness = rgb2lab(rgb)[..., 0]  # 0 = black, 100 = white
    p5, p95 = np.percentile(lightness, [5, 95])
    return {
        "brightness": round(float(lightness.mean() / 100), 3),
        "shadow_share": round(float((lightness < 20).mean()), 3),
        "highlight_share": round(float((lightness > 97).mean()), 3),
        "contrast": round(float((p95 - p5) / 100), 3),
    }


def noise_sigma(gray: np.ndarray) -> float:
    """Immerkaer's fast noise estimate (1996): a filter that cancels smooth
    image structure, so what remains is mostly noise."""
    kernel = np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], np.float64)
    response = cv2.filter2D(gray.astype(np.float64), -1, kernel)[1:-1, 1:-1]
    h, w = gray.shape
    return float(np.sqrt(np.pi / 2) * np.abs(response).sum() / (6 * (w - 2) * (h - 2)))


def measure_detail(rgb: np.ndarray) -> dict:
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    edges = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 50, 150)
    return {
        "sharpness": round(float(cv2.Laplacian(gray, cv2.CV_64F).var()), 1),
        "noise_sigma": round(noise_sigma(gray), 2),
        "clutter": round(float((edges > 0).mean()), 3),
    }


def measure_color(rgb: np.ndarray) -> dict:
    # How strong the colors are (Hasler and Suesstrunk colorfulness)
    r, g, b = [rgb[..., i].astype(float) for i in range(3)]
    rg, yb = r - g, 0.5 * (r + g) - b
    colorfulness = np.hypot(rg.std(), yb.std()) + 0.3 * np.hypot(rg.mean(), yb.mean())
    return {"colorfulness": round(float(colorfulness), 1)}


def measure(rgb: np.ndarray) -> dict:
    """All the measurements in one dictionary."""
    return {**measure_light(rgb), **measure_detail(rgb), **measure_color(rgb)}


def photo_basics(path: Path) -> dict:
    """Size of the photo as given (before the measuring copy is made)."""
    with Image.open(path) as img:
        width, height = ImageOps.exif_transpose(img).size
    return {"width": width, "height": height, "short_side": min(width, height)}


def ai_metadata(path: Path) -> bool:
    """True if the file's metadata says generative AI made it. Absence proves nothing."""
    data = path.read_bytes()
    return any(marker in data for marker in AI_SOURCE_TYPES)


if __name__ == "__main__":
    import json
    import sys

    target = Path(sys.argv[1])
    print(json.dumps({**photo_basics(target), **measure(load(target)), "ai_metadata": ai_metadata(target)}, indent=2))
