"""Derived copies of an original photo: the model copy and the display thumbnail.

Both come from the same prepared raster (`shared/image_prep.py`). They are stored once per
image in object storage, so equal bytes share them, and listed in `ImageBlob.derived_keys`
under a name that carries the prep version and its parameters. A changed setting or prep
version therefore gets its own copy and never reads a stale one. Retries reuse the stored
copy instead of decoding the original again.
"""

import base64
import json
from dataclasses import dataclass

from django.conf import settings
from django.db import transaction

from modules.submissions.models import ImageBlob
from shared import image_prep
from shared.image_prep import PREP_VERSION, Prepared
from shared.storage import StoredObjectMissing, get_storage


@dataclass(frozen=True)
class ModelCopy:
    """What the worker needs to call the model: the JPEG it sees and the facts prep recorded."""

    jpeg: bytes
    metadata: dict
    info: dict

    def data_url(self) -> str:
        return "data:image/jpeg;base64," + base64.b64encode(self.jpeg).decode()


def model_copy_name() -> str:
    return (
        f"model:{PREP_VERSION}:{settings.VISION_MODEL_IMAGE_MAX_SIDE}"
        f":q{settings.VISION_MODEL_IMAGE_JPEG_QUALITY}"
    )


def thumbnail_name() -> str:
    return f"thumbnail:{PREP_VERSION}:{image_prep.THUMBNAIL_SIDE}"


def _key(blob: ImageBlob, name: str, extension: str) -> str:
    return f"derived/{blob.sha256[:2]}/{blob.sha256}/{name.replace(':', '-')}{extension}"


def _store(blob: ImageBlob, objects: dict[str, tuple[str, bytes, str]]) -> None:
    """Write each object, then record all their keys in one locked update.

    `objects` maps a derived_keys name to (extension, bytes, content type). Keys are content
    addressed, so two workers storing the same copy write the same bytes to the same key.
    """
    storage = get_storage()
    keys = {}
    for name, (extension, data, content_type) in objects.items():
        keys[name] = _key(blob, name, extension)
        storage.put(keys[name], data, content_type)
    with transaction.atomic():
        locked = ImageBlob.objects.select_for_update().filter(pk=blob.pk).first()
        if locked is None:
            return
        locked.derived_keys = {**locked.derived_keys, **keys}
        locked.save(update_fields=["derived_keys"])
        blob.derived_keys = locked.derived_keys


def store_derivatives(blob: ImageBlob, prepared: Prepared, *, replace: bool = False) -> None:
    """Store the model copy (with its sidecar) and the thumbnail unless they already exist.

    With `replace`, objects already listed are written again: used when one was lost from
    the bucket.
    """
    wanted = {}
    model = model_copy_name()
    if replace or model not in blob.derived_keys:
        sidecar = json.dumps({"metadata": prepared.metadata, "info": prepared.info})
        wanted[model] = (".jpg", prepared.model_jpeg, "image/jpeg")
        wanted[f"{model}:facts"] = (".json", sidecar.encode(), "application/json")
    if replace or thumbnail_name() not in blob.derived_keys:
        wanted[thumbnail_name()] = (
            ".jpg",
            image_prep.thumbnail_jpeg(prepared),
            "image/jpeg",
        )
    if wanted:
        _store(blob, wanted)


def _read(key: str) -> bytes:
    stream = get_storage().open(key)
    try:
        return stream.read()
    finally:
        stream.close()


def _prepared_from_original(blob: ImageBlob) -> Prepared:
    if blob.purged_at is not None:
        raise StoredObjectMissing
    return image_prep.prepare(_read(blob.original_key))


def model_copy_for(blob: ImageBlob) -> ModelCopy:
    """The stored model copy, made from the original the first time it is needed.

    Raises StoredObjectMissing when the original is gone and StorageUnavailable when the
    store cannot be reached.
    """
    name = model_copy_name()
    keys = blob.derived_keys
    if name in keys and f"{name}:facts" in keys:
        try:
            facts = json.loads(_read(keys[f"{name}:facts"]))
            return ModelCopy(_read(keys[name]), facts["metadata"], facts["info"])
        except StoredObjectMissing:
            pass  # the copy was lost from the bucket; make it again from the original
    prepared = _prepared_from_original(blob)
    store_derivatives(blob, prepared, replace=name in keys)
    return ModelCopy(prepared.model_jpeg, prepared.metadata, prepared.info)


def thumbnail_for(blob: ImageBlob) -> bytes:
    """The stored thumbnail, made the first time it is asked for (photos stored before
    thumbnails existed have none)."""
    name = thumbnail_name()
    if name in blob.derived_keys:
        try:
            return _read(blob.derived_keys[name])
        except StoredObjectMissing:
            pass
    prepared = _prepared_from_original(blob)
    store_derivatives(blob, prepared, replace=name in blob.derived_keys)
    return image_prep.thumbnail_jpeg(prepared)
