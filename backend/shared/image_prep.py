"""The one shared image-preparation step.

The analysis worker and the admin guideline test both call `prepare`, so the model sees the
same pixels everywhere: EXIF orientation applied, any ICC profile converted to sRGB,
transparency composited on white, the longest side capped, and a JPEG without metadata.
A display thumbnail is cut from the same prepared raster.

The code is the alignlyphotos package's (`alignlyphotos.images`), so the app and the package
send the model the same pixels; this module only fills in the app's settings.
"""

from alignlyphotos import images
from alignlyphotos.images import (  # noqa: F401 - re-exported
    PREP_VERSION,
    THUMBNAIL_SIDE,
    ImageRejected,
    Prepared,
    thumbnail_jpeg,
)
from django.conf import settings


def prepare(data: bytes, *, max_side: int | None = None, jpeg_quality: int | None = None):
    """Decode `data` and build everything derived from it. Raises ImageRejected."""
    return images.prepare(
        data,
        max_side=max_side or settings.VISION_MODEL_IMAGE_MAX_SIDE,
        jpeg_quality=jpeg_quality or settings.VISION_MODEL_IMAGE_JPEG_QUALITY,
    )
