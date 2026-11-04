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

# extension -> (formats Pillow may report, the one MIME type allowed)
ALLOWED = {
    ".jpg": ({"JPEG", "MPO"}, "image/jpeg"),
    ".jpeg": ({"JPEG", "MPO"}, "image/jpeg"),
    ".png": ({"PNG"}, "image/png"),
}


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
        raise UnsupportedMediaType(upload.content_type)
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format not in expected[0]:
                raise ValueError
            width, height = image.size
            if width < 1 or height < 1 or width * height > MAX_IMAGE_PIXELS:
                raise ValueError
            image.verify()  # checks the file structure; must come straight after open
        with Image.open(io.BytesIO(data)) as image:
            orientation = image.getexif().get(EXIF_ORIENTATION)
            image.load()  # decodes every pixel, so a cut-off file fails here
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise UnsupportedMediaType(
            upload.content_type, "Choose a valid JPEG or PNG image."
        ) from None
    return ValidatedImage(
        data=data,
        mime_type=expected[1],
        extension=".jpg" if expected[1] == "image/jpeg" else ".png",
        width=width,
        height=height,
        orientation=orientation if isinstance(orientation, int) else None,
        sha256=hashlib.sha256(data).hexdigest(),
    )
