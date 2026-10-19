"""Measure the photo with plain code. No AI here."""

import cv2
import numpy as np
from PIL import Image, ImageOps
from skimage.color import deltaE_ciede2000, rgb2lab

MAX_SIDE = 896  # resize so every photo is measured at the same size


def load(path):
    """Open the photo, turn it upright, and make a smaller copy for measuring."""
    img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    return np.asarray(img)


def measure_light(rgb):
    lightness = rgb2lab(rgb)[..., 0]  # 0 = black, 100 = white

    brightness = lightness.mean() / 100
    shadow_share = (lightness < 20).mean()
    highlight_share = (lightness > 97).mean()
    p5, p95 = np.percentile(lightness, [5, 95])
    contrast = (p95 - p5) / 100

    return {
        "brightness": round(float(brightness), 3),
        "shadow_share": round(float(shadow_share), 3),
        "highlight_share": round(float(highlight_share), 3),
        "contrast": round(float(contrast), 3),
    }
def measure_detail(rgb):
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)

    sharpness = cv2.Laplacian(gray, cv2.CV_64F).var()
    edges = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 50, 150)
    clutter = (edges > 0).mean()

    return {
        "sharpness": round(float(sharpness), 1),
        "clutter": round(float(clutter), 3),
    }


def measure_color(rgb, brand_colors):
    # How strong the colors are (Hasler and Suesstrunk colorfulness)
    r, g, b = [rgb[..., i].astype(float) for i in range(3)]
    rg, yb = r - g, 0.5 * (r + g) - b
    colorfulness = np.hypot(rg.std(), yb.std()) + 0.3 * np.hypot(rg.mean(), yb.mean())

    # The 5 main colors in the photo
    small = cv2.resize(rgb, (128, 128)).reshape(-1, 3).astype(np.float32)
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0)
    _, labels, centers = cv2.kmeans(small, 5, None, criteria, 3, cv2.KMEANS_PP_CENTERS)
    shares = np.bincount(labels.ravel(), minlength=5) / labels.size
    order = np.argsort(-shares)
    main_colors = [("#%02x%02x%02x" % tuple(int(c) for c in centers[i]), round(float(shares[i]), 2)) for i in order]

    # How close the nearest main color is to a brand color (lower = closer)
    brand_lab = rgb2lab(np.array([[hex_to_rgb(h) for h in brand_colors]], dtype=np.uint8))[0]
    main_lab = rgb2lab(centers[order][None].astype(np.uint8))[0]
    nearest = min(deltaE_ciede2000(m, b) for m in main_lab for b in brand_lab)

    return {
        "colorfulness": round(float(colorfulness), 1),
        "main_colors": main_colors,
        "nearest_brand_distance": round(float(nearest), 1),
    }


def measure(rgb, brand_colors):
    """All the measurements in one dictionary."""
    return {**measure_light(rgb), **measure_detail(rgb), **measure_color(rgb, brand_colors)}


def hex_to_rgb(h):
    h = h.lstrip("#")
    return [int(h[i : i + 2], 16) for i in (0, 2, 4)]

if __name__ == "__main__":
    import sys

    print(measure(load(sys.argv[1]), ["#004879", "#d03027"]))