"""One shared image-preparation step, so the model and the measurements see the same pixels.

EXIF orientation applied, ICC profile converted to sRGB, transparency composited on white. Model input is
additionally downsampled to a 1024 px longest side and encoded as an EXIF-free JPEG.
"""
from __future__ import annotations

import base64
import io
from dataclasses import dataclass

import numpy as np
from PIL import ExifTags, Image, ImageCms, ImageOps

MAX_BYTES = 20 * 1024 * 1024
MIN_SIDE = 64
MODEL_SIDE = 1024
ALLOWED_FORMATS = {"JPEG": "image/jpeg", "PNG": "image/png"}

# Numeric capture settings that may be passed to the model. Free text, GPS and camera/owner identifiers never are.
CAPTURE_TAGS = {0x920A: "focal_length_mm", 0xA405: "focal_length_35mm_equivalent_mm", 0x829D: "f_number",
                0x829A: "exposure_seconds", 0x8827: "iso", 0x9209: "flash_code"}


class ImageRejected(ValueError):
    pass


@dataclass
class Prepared:
    rgb: Image.Image  # oriented, sRGB, opaque, full resolution
    info: dict  # what preparation did
    metadata: dict  # what the file actually contained (for display and storage)
    model_metadata: dict  # the subset passed to the model
    model_jpeg: bytes
    model_size: tuple[int, int]

    def data_url(self) -> str:
        return "data:image/jpeg;base64," + base64.b64encode(self.model_jpeg).decode()


def _to_8bit(im: Image.Image) -> Image.Image:
    if im.mode in ("I;16", "I;16L", "I;16B", "I"):
        arr = np.asarray(im, dtype=np.float64)
        scale = 65535.0 if arr.max() > 255 else 255.0
        return Image.fromarray((arr / scale * 255).clip(0, 255).astype(np.uint8), "L")
    return im


def _to_srgb_rgba(im: Image.Image, icc: bytes | None) -> tuple[Image.Image, str]:
    """RGBA in sRGB. The ICC conversion touches colour channels only; alpha is carried over unchanged."""
    rgba = _to_8bit(im).convert("RGBA")
    if not icc:
        return rgba, "assumed_srgb_no_profile"
    try:
        rgb = ImageCms.profileToProfile(rgba.convert("RGB"), ImageCms.ImageCmsProfile(io.BytesIO(icc)),
                                        ImageCms.createProfile("sRGB"), outputMode="RGB")
    except (OSError, ValueError, ImageCms.PyCMSError):
        return rgba, "invalid_icc_assumed_srgb"
    rgb.putalpha(rgba.getchannel("A"))
    return rgb, "icc_converted_to_srgb"


def _flatten(rgba: Image.Image) -> tuple[Image.Image, float]:
    """Composite on white. Returns the opaque RGB image and the share of not fully opaque pixels."""
    share = float((np.asarray(rgba.getchannel("A")) < 255).mean())
    background = Image.new("RGB", rgba.size, "white")
    background.paste(rgba, mask=rgba.getchannel("A"))
    return background, share


def _exif_summary(im: Image.Image) -> tuple[dict, dict]:
    """Display-safe EXIF tags (name -> short string) and the numeric capture settings."""
    exif = im.getexif()
    tags, capture = {}, {}
    if not len(exif):
        return tags, capture
    merged = dict(exif)
    try:
        merged.update(exif.get_ifd(0x8769))
    except (KeyError, ValueError, SyntaxError):
        pass
    for tag, value in merged.items():
        name = ExifTags.TAGS.get(tag, f"tag_{tag}")
        if tag in (0x8769, 0x8825, 0x927C, 0x9286):  # sub-IFD pointers, MakerNote, UserComment
            continue
        if isinstance(value, bytes):
            value = f"<{len(value)} bytes>"
        tags[name] = str(value)[:80]
        if tag in CAPTURE_TAGS:
            try:
                capture[CAPTURE_TAGS[tag]] = float(value)
            except (TypeError, ValueError):
                pass
    if exif.get(0x8825):
        tags["GPSInfo"] = "present (not shown, never sent to the model)"
    return tags, capture


def prepare(data: bytes, filename: str = "") -> Prepared:
    if len(data) > MAX_BYTES:
        raise ImageRejected(f"image is larger than {MAX_BYTES // (1024 * 1024)} MB")
    try:
        source = Image.open(io.BytesIO(data))
        source.load()
    except Exception as exc:  # noqa: BLE001 - Pillow raises many types for corrupt or hostile files
        raise ImageRejected("file is not a readable image") from exc
    if source.format not in ALLOWED_FORMATS:
        raise ImageRejected(f"only JPEG and PNG are accepted (this file decoded as {source.format})")
    if min(source.size) < MIN_SIDE:
        raise ImageRejected(f"image is smaller than {MIN_SIDE} px on a side")
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if extension and extension not in ("jpg", "jpeg", "png"):
        raise ImageRejected(f"file extension .{extension} is not .jpg, .jpeg or .png")

    exif_tags, capture = _exif_summary(source)
    icc = source.info.get("icc_profile")
    png_text = sorted(getattr(source, "text", {}).keys()) if source.format == "PNG" else []
    metadata = {
        "format": source.format, "width": source.width, "height": source.height, "mode": source.mode,
        "icc_profile": "yes" if icc else "none", "exif_tag_count": len(exif_tags),
        "exif_tags": exif_tags or "none", "png_text_chunks": png_text or "none",
        "alpha_channel": "A" in source.getbands() or "transparency" in source.info,
    }

    rgba, color = _to_srgb_rgba(ImageOps.exif_transpose(source), icc)
    rgb, alpha_share = _flatten(rgba)

    model_image = rgb.copy()
    model_image.thumbnail((MODEL_SIDE, MODEL_SIDE), Image.Resampling.LANCZOS)  # never upscales
    buffer = io.BytesIO()
    model_image.save(buffer, format="JPEG", quality=92)  # no exif= argument: derivative carries no metadata

    info = {"orientation_applied": True, "oriented_size": list(rgb.size), "model_size": list(model_image.size),
            "alpha_fraction_below_opaque": round(alpha_share, 6), "alpha_background": "white", "color_management": color}
    model_metadata = {"format": source.format, "original_width": source.width, "original_height": source.height,
                      "mode": source.mode, **capture}
    return Prepared(rgb=rgb, info=info, metadata=metadata, model_metadata=model_metadata,
                    model_jpeg=buffer.getvalue(), model_size=model_image.size)
