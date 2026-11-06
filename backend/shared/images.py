"""Check that an uploaded file really is a JPEG or PNG before anything stores it.

The browser's file type and the file name are only hints. The image is decoded
with Pillow, and its real format must agree with both. Same limits as the
temporary guideline test: 20 MB and 40 megapixels.
"""

import hashlib
import io
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, UnidentifiedImageError
from rest_framework.exceptions import UnsupportedMediaType

from shared.api.exceptions import PayloadTooLarge

MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
EXIF_ORIENTATION = 0x0112
INVALID_IMAGE = "Choose a valid JPEG or PNG image."

# extension -> (formats Pillow may report, the one MIME type allowed)
ALLOWED = {
    ".jpg": ({"JPEG", "MPO"}, "image/jpeg"),
    ".jpeg": ({"JPEG", "MPO"}, "image/jpeg"),
    ".png": ({"PNG"}, "image/png"),
}


class ImageRejected(UnsupportedMediaType):
    """415 that says why: `unsupported_type`, `too_many_pixels` or `unreadable`."""

    def __init__(self, media_type, reason, detail=None):
        super().__init__(media_type, detail)
        self.reason = reason


@dataclass(frozen=True)
class ValidatedImage:
    data: bytes
    mime_type: str
    extension: str
    width: int
    height: int
    orientation: int | None
    sha256: str


def read_validated_image(upload) -> ValidatedImage:
    if upload.size > MAX_IMAGE_BYTES:
        raise PayloadTooLarge()
    data = upload.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise PayloadTooLarge()
    extension = Path(upload.name or "").suffix.lower()
    expected = ALLOWED.get(extension)
    if expected is None or upload.content_type != expected[1]:
        raise ImageRejected(upload.content_type, "unsupported_type")
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format not in expected[0]:
                raise ImageRejected(upload.content_type, "unsupported_type", INVALID_IMAGE)
            width, height = image.size
            if width * height > MAX_IMAGE_PIXELS:
                raise ImageRejected(upload.content_type, "too_many_pixels", INVALID_IMAGE)
            if width < 1 or height < 1:
                raise ValueError
            image.verify()  # checks the file structure; must come straight after open
        with Image.open(io.BytesIO(data)) as image:
            orientation = image.getexif().get(EXIF_ORIENTATION)
            image.load()  # decodes every pixel, so a cut-off file fails here
    except Image.DecompressionBombError:
        raise ImageRejected(upload.content_type, "too_many_pixels", INVALID_IMAGE) from None
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError):
        raise ImageRejected(upload.content_type, "unreadable", INVALID_IMAGE) from None
    return ValidatedImage(
        data=data,
        mime_type=expected[1],
        extension=".jpg" if expected[1] == "image/jpeg" else ".png",
        width=width,
        height=height,
        orientation=orientation if isinstance(orientation, int) else None,
        sha256=hashlib.sha256(data).hexdigest(),
    )
