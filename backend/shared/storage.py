"""Object storage boundary. Image bytes live here, never in Postgres.

Every read and write of stored files goes through `get_storage()`, the same way
every model call goes through shared/vision.py. Keys are internal: they are
never sent to the browser, and downloads are streamed through Django.

Two backends:
- "s3": any S3-compatible store through boto3 (MinIO locally).
- "memory": a dict in this process, for tests. Nothing leaves the process.
"""

import logging
from typing import BinaryIO, Protocol

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings

logger = logging.getLogger(__name__)


class StorageUnavailable(Exception):
    """The store could not be reached or refused the request. Details go to the logs."""


class StoredObjectMissing(Exception):
    """The key is not in the bucket."""


class ObjectStorage(Protocol):
    def put(self, key: str, data: bytes, content_type: str) -> None: ...

    def open(self, key: str) -> BinaryIO: ...

    def check(self) -> None: ...


class S3Storage:
    def __init__(self):
        self.bucket = settings.STORAGE_BUCKET
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.STORAGE_ENDPOINT_URL,
            region_name=settings.STORAGE_REGION,
            aws_access_key_id=settings.STORAGE_ACCESS_KEY,
            aws_secret_access_key=settings.STORAGE_SECRET_KEY.get_secret_value(),
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},  # MinIO serves buckets by path
                connect_timeout=5,
                read_timeout=30,
                retries={"max_attempts": 3, "mode": "standard"},
            ),
        )

    def put(self, key, data, content_type):
        try:
            self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)
        except (BotoCoreError, ClientError) as exc:
            _log_failure("put", exc)
            raise StorageUnavailable from None

    def open(self, key):
        try:
            return self.client.get_object(Bucket=self.bucket, Key=key)["Body"]
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in ("NoSuchKey", "404"):
                raise StoredObjectMissing from None
            _log_failure("get", exc)
            raise StorageUnavailable from None
        except BotoCoreError as exc:
            _log_failure("get", exc)
            raise StorageUnavailable from None

    def check(self):
        """Raise StorageUnavailable unless the bucket exists and the credentials work."""
        try:
            self.client.head_bucket(Bucket=self.bucket)
        except (BotoCoreError, ClientError) as exc:
            _log_failure("head_bucket", exc)
            raise StorageUnavailable from None


class MemoryStorage:
    """Test double. Shared by every instance so a test can look inside it."""

    objects: dict[str, tuple[bytes, str]] = {}

    def put(self, key, data, content_type):
        self.objects[key] = (bytes(data), content_type)

    def open(self, key):
        import io

        if key not in self.objects:
            raise StoredObjectMissing
        return io.BytesIO(self.objects[key][0])

    def check(self):
        return None


def get_storage() -> ObjectStorage:
    return MemoryStorage() if settings.STORAGE_BACKEND == "memory" else S3Storage()


def _log_failure(operation, exc):
    # The error class and code are safe to log. Keys, bytes and credentials are not.
    code = exc.response.get("Error", {}).get("Code") if isinstance(exc, ClientError) else None
    logger.warning(
        "Storage call failed",
        extra={"operation": operation, "error_class": type(exc).__name__, "error_code": code},
    )
