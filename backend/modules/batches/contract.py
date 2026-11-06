"""Fixed vocabulary of the batch contract (ADR 0014, `docs/API_CONTRACT.md`).

Plain constants shared by the models, the serializers and the upload service, so the API
documents one set of statuses, rejection codes and limits.
"""

MAX_PHOTOS_PER_BATCH = 1000  # accepted and rejected photo records together
MAX_BATCH_NAME_CHARS = 120

DRAFT, QUEUED, PROCESSING, CANCELLING, COMPLETED = (
    "draft",
    "queued",
    "processing",
    "cancelling",
    "completed",
)
BATCH_STATUSES = [DRAFT, QUEUED, PROCESSING, CANCELLING, COMPLETED]

# A file that failed the upload checks is recorded with one of these codes and a fixed safe
# sentence. No image is stored for it.
REJECTIONS = {
    "unsupported_type": "Only JPEG and PNG photos are accepted.",
    "too_large": "The photo is larger than 20 MB.",
    "too_many_pixels": "The photo is larger than 40 megapixels.",
    "unreadable": "The file could not be read as an image.",
}
