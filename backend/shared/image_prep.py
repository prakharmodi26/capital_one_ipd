"""The one shared image-preparation step.

The analysis worker and the admin guideline test both call `prepare`, so the model sees the
same pixels everywhere: EXIF orientation applied, any ICC profile converted to sRGB,
transparency composited on white, the longest side capped, and a JPEG without metadata.
A display thumbnail is cut from the same prepared raster.

Ported from prototype/imageprep.py, without NumPy (it joins the backend with the pixel
measurements).
"""

import base64
import io
import math
from dataclasses import dataclass

from django.conf import settings
from PIL import Image, ImageCms, ImageOps

# Part of every derived object's key. Bump it when the pixels `prepare` produces would change.
PREP_VERSION = "prep-1"
THUMBNAIL_SIDE = 320
THUMBNAIL_JPEG_QUALITY = 85
ALLOWED_FORMATS = {"JPEG", "MPO", "PNG"}

# Numeric capture settings that may be stored and passed on. Free text, GPS and
# camera or owner identifiers never are (docs/VISUAL_ANALYSIS.md, "Metadata").
CAPTURE_TAGS = {
    0x920A: "focal_length_mm",
    0xA405: "focal_length_35mm_equivalent_mm",
    0x829D: "f_number",
    0x829A: "exposure_seconds",
    0x8827: "iso",
    0x9209: "flash_code",
}
EXIF_ORIENTATION = 0x0112
EXIF_SUB_IFD = 0x8769
EXIF_COLOR_SPACE = 0xA001
CAMERA_IDENTITY_TAGS = (0x010F, 0x0110)  # Make, Model: only their presence is used
_SIXTEEN_BIT_MODES = {"I", "I;16", "I;16L", "I;16B", "I;16N"}


class ImageRejected(ValueError):
    """The bytes are not an image this step can prepare."""


@dataclass
class Prepared:
    rgb: Image.Image  # oriented, sRGB, opaque, full resolution
    info: dict  # what preparation did
    metadata: dict  # whitelisted facts about the file (numbers and enumerated values only)
    model_jpeg: bytes  # capped longest side, no metadata
    model_size: tuple[int, int]

    def data_url(self) -> str:
        return "data:image/jpeg;base64," + base64.b64encode(self.model_jpeg).decode()


def _to_8bit(image: Image.Image) -> Image.Image:
    if image.mode in _SIXTEEN_BIT_MODES:
        _, high = image.getextrema()
        factor = 255.0 / (65535.0 if high > 255 else 255.0)
        return image.convert("I").point(lambda v: v * factor).convert("L")
    return image


def _to_srgb_rgba(image: Image.Image, icc: bytes | None) -> tuple[Image.Image, str]:
    """RGBA in sRGB. The ICC conversion touches colour channels only; alpha is carried over."""
    rgba = _to_8bit(image).convert("RGBA")
    if not icc:
        return rgba, "assumed_srgb_no_profile"
    try:
        rgb = ImageCms.profileToProfile(
            rgba.convert("RGB"),
            ImageCms.ImageCmsProfile(io.BytesIO(icc)),
            ImageCms.createProfile("sRGB"),
            outputMode="RGB",
        )
    except (OSError, ValueError, ImageCms.PyCMSError):
        return rgba, "invalid_icc_assumed_srgb"
    rgb.putalpha(rgba.getchannel("A"))
    return rgb, "icc_converted_to_srgb"


def _flatten(rgba: Image.Image) -> tuple[Image.Image, float]:
    """Composite on white. Returns the opaque RGB image and the share of not fully opaque pixels."""
    histogram = rgba.getchannel("A").histogram()
    share = 1 - histogram[255] / max(sum(histogram), 1)
    background = Image.new("RGB", rgba.size, "white")
    background.paste(rgba, mask=rgba.getchannel("A"))
    return background, share


def _color_space(icc: bytes | None, exif_color_space) -> str | None:
    """An enumerated name for the file's colour space. Profile text is read here and dropped."""
    if icc:
        try:
            description = ImageCms.getProfileDescription(
                ImageCms.ImageCmsProfile(io.BytesIO(icc))
            ).lower()
        except (OSError, ValueError, ImageCms.PyCMSError):
            return "other"
        if "srgb" in description:
            return "sRGB"
        if "p3" in description:
            return "Display P3"
        if "adobe" in description:
            return "Adobe RGB"
        return "other"
    return "sRGB" if exif_color_space == 1 else None


def _capture_settings(image: Image.Image) -> tuple[int | None, dict, bool, object]:
    """The EXIF orientation, the numeric capture settings, whether the file names a camera,
    and the EXIF colour-space code. No free text is read."""
    exif = image.getexif()
    if not len(exif):
        return None, {}, False, None
    merged = dict(exif)
    try:
        merged.update(exif.get_ifd(EXIF_SUB_IFD))
    except (KeyError, ValueError, SyntaxError):
        pass
    capture = {}
    for tag, name in CAPTURE_TAGS.items():
        try:
            value = float(merged[tag])
        except (KeyError, TypeError, ValueError, ArithmeticError):
            continue
        if math.isfinite(value):
            capture[name] = value
    orientation = merged.get(EXIF_ORIENTATION)
    has_camera = bool(capture) or any(tag in merged for tag in CAMERA_IDENTITY_TAGS)
    return (
        orientation if isinstance(orientation, int) else None,
        capture,
        has_camera,
        merged.get(EXIF_COLOR_SPACE),
    )


def prepare(data: bytes, *, max_side: int | None = None, jpeg_quality: int | None = None):
    """Decode `data` and build everything derived from it. Raises ImageRejected."""
    max_side = max_side or settings.VISION_MODEL_IMAGE_MAX_SIDE
    jpeg_quality = jpeg_quality or settings.VISION_MODEL_IMAGE_JPEG_QUALITY
    try:
        source = Image.open(io.BytesIO(data))
        source.load()
    except Exception as exc:  # noqa: BLE001 - Pillow raises many types for corrupt or hostile files
        raise ImageRejected("file is not a readable image") from exc
    if source.format not in ALLOWED_FORMATS:
        raise ImageRejected("only JPEG and PNG are accepted")

    orientation, capture, has_camera_data, exif_color_space = _capture_settings(source)
    icc = source.info.get("icc_profile")
    width, height = source.size
    metadata = {
        "format": "JPEG" if source.format == "MPO" else source.format,
        "width": width,
        "height": height,
        "mode": source.mode,
        "bit_depth": 16 if source.mode in _SIXTEEN_BIT_MODES else 8,
        "aspect_ratio": round(width / height, 4),
        "megapixels": round(width * height / 1_000_000, 2),
        "orientation": orientation,
        "has_icc_profile": bool(icc),
        "color_space": _color_space(icc, exif_color_space),
        "has_alpha": "A" in source.getbands() or "transparency" in source.info,
        "has_camera_data": has_camera_data,
        **capture,
    }

    rgba, color = _to_srgb_rgba(ImageOps.exif_transpose(source), icc)
    rgb, alpha_share = _flatten(rgba)

    model_image = rgb.copy()
    model_image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)  # never upscales
    buffer = io.BytesIO()
    model_image.save(buffer, format="JPEG", quality=jpeg_quality)  # no exif: no metadata survives

    info = {
        "prep_version": PREP_VERSION,
        "orientation_applied": True,
        "oriented_size": list(rgb.size),
        "model_size": list(model_image.size),
        "alpha_fraction_below_opaque": round(alpha_share, 6),
        "alpha_background": "white",
        "color_management": color,
    }
    return Prepared(
        rgb=rgb,
        info=info,
        metadata=metadata,
        model_jpeg=buffer.getvalue(),
        model_size=model_image.size,
    )


def thumbnail_jpeg(prepared: Prepared, *, side: int = THUMBNAIL_SIDE) -> bytes:
    """A display thumbnail cut from the prepared raster (about `side` px, no metadata)."""
    image = prepared.rgb.copy()
    image.thumbnail((side, side), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=THUMBNAIL_JPEG_QUALITY)
    return buffer.getvalue()
