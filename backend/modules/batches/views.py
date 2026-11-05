"""Stub batch endpoints: fixed fake data in the final shapes (ADR 0014).

Nothing is stored. A new batch or photo gets a new id that later calls cannot find; use the
fixed batches in `shared/stubs.py` to try the other actions. The rules are the real ones:
everyone may read, only the creator or an admin may change a batch.
"""

import uuid

from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied, UnsupportedMediaType
from rest_framework.generics import ListAPIView
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from modules.analysis.models import AnalysisRun
from modules.batches.serializers import (
    BatchCreateSerializer,
    BatchFilterSerializer,
    BatchPhotoFilterSerializer,
    BatchPhotoSerializer,
    BatchSerializer,
    BatchStartSerializer,
    BatchUploadSerializer,
)
from shared import stubs
from shared.api.error_schema import error_response
from shared.api.exceptions import Conflict, PayloadTooLarge
from shared.images import read_validated_image

NOT_OWNER = error_response("FORBIDDEN: only the batch creator or an admin may do this.")
NOT_FOUND = error_response("NOT_FOUND")
RATE_LIMITED = error_response("RATE_LIMITED, with a Retry-After header.")


def user_ref(user):
    return {"id": user.pk, "username": user.username}


def find_batch(batch_id):
    batch = next((b for b in stubs.BATCHES if b["id"] == batch_id), None)
    if batch is None:
        raise NotFound()
    return batch


def find_own_batch(request, batch_id):
    batch = find_batch(batch_id)
    if not stubs.can_act_on(request.user, batch["created_by"]):
        raise PermissionDenied()
    return batch


def _progress(batch, **counts):
    return {**batch["progress"], **counts}


class BatchListCreateView(ListAPIView):
    serializer_class = BatchSerializer

    def get_queryset(self):
        filters = BatchFilterSerializer(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        want = filters.validated_data
        return [
            b
            for b in stubs.BATCHES
            if want.get("status") in (None, b["status"])
            and want.get("created_by") in (None, b["created_by"]["id"])
        ]

    @extend_schema(request=BatchCreateSerializer, responses={201: BatchSerializer})
    def post(self, request):
        data = BatchCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        now = timezone.now()
        name = data.validated_data.get("name") or f"Batch {now:%Y-%m-%d %H:%M} UTC"
        empty = {k: 0 for k in stubs.BATCHES[0]["progress"]}
        batch = {
            **stubs.BATCHES[0],
            "id": uuid.uuid4(),
            "name": name,
            "status": "draft",
            "context": None,
            "created_by": user_ref(request.user),
            "created_at": now,
            "started_at": None,
            "finished_at": None,
            "guideline_version_id": None,
            "guideline_sequence": None,
            "waiting_for_model": False,
            "progress": empty,
        }
        return Response(BatchSerializer(batch).data, status=status.HTTP_201_CREATED)


class BatchDetailView(APIView):
    @extend_schema(responses={200: BatchSerializer, 404: NOT_FOUND})
    def get(self, request, batch_id):
        return Response(BatchSerializer(find_batch(batch_id)).data)


class BatchPhotosView(ListAPIView):
    serializer_class = BatchPhotoSerializer

    def get_queryset(self):
        batch = find_batch(self.kwargs["batch_id"])
        filters = BatchPhotoFilterSerializer(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        want = filters.validated_data.get("status")
        photos = stubs.BATCH_PHOTOS.get(batch["id"], [])
        if want == "rejected":
            return [p for p in photos if p["state"] == "rejected"]
        return [p for p in photos if want in (None, p["status"])]


def _rejection(exc):
    if isinstance(exc, PayloadTooLarge):
        return "too_large", "The photo is larger than 20 MB."
    if "valid JPEG or PNG" in str(exc.detail):
        return "unreadable", "The file could not be read as an image."
    return "unsupported_type", "Only JPEG and PNG photos are accepted."


class BatchUploadView(APIView):
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        request=BatchUploadSerializer,
        responses={
            201: BatchPhotoSerializer,
            403: NOT_OWNER,
            404: NOT_FOUND,
            409: error_response("BATCH_NOT_DRAFT, or BATCH_FULL at 1,000 photo records."),
            429: RATE_LIMITED,
        },
    )
    def post(self, request, batch_id):
        """Send one photo. A bad file is not an error: it is recorded as a rejected photo."""
        batch = find_own_batch(request, batch_id)
        upload = BatchUploadSerializer(data=request.data)
        upload.is_valid(raise_exception=True)
        if batch["status"] != "draft":
            raise Conflict("BATCH_NOT_DRAFT", "This batch has started and cannot take more photos.")
        file = upload.validated_data["file"]
        photo = {
            "id": uuid.uuid4(),
            "filename": file.name[:255],
            "size_bytes": file.size,
            "state": "accepted",
            "rejection_code": None,
            "rejection_message": None,
            "submission_id": uuid.uuid4(),
            "run_id": None,
            "status": None,
            "retry_at": None,
            **stubs.NO_FAILURE,
            "uploaded_by": user_ref(request.user),
            "created_at": timezone.now(),
        }
        try:
            read_validated_image(file)
        except (PayloadTooLarge, UnsupportedMediaType) as exc:
            code, message = _rejection(exc)
            photo.update(
                state="rejected",
                rejection_code=code,
                rejection_message=message,
                submission_id=None,
            )
        return Response(BatchPhotoSerializer(photo).data, status=status.HTTP_201_CREATED)


class BatchStartView(APIView):
    @extend_schema(
        request=BatchStartSerializer,
        responses={
            202: BatchSerializer,
            403: NOT_OWNER,
            404: NOT_FOUND,
            409: error_response(
                "BATCH_NOT_DRAFT, BATCH_EMPTY (no accepted photos), NO_ACTIVE_GUIDELINE, "
                "or NO_ANSWER_CARD (the active guideline version has no answer card)."
            ),
        },
    )
    def post(self, request, batch_id):
        """Pin the active guideline, lock the photos and queue every accepted photo."""
        batch = find_own_batch(request, batch_id)
        data = BatchStartSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        if batch["status"] != "draft":
            raise Conflict("BATCH_NOT_DRAFT", "This batch has already started.")
        accepted = batch["progress"]["accepted"]
        if accepted == 0:
            raise Conflict("BATCH_EMPTY", "Add at least one accepted photo before starting.")
        now = timezone.now()
        started = {
            **batch,
            "status": "queued",
            "context": data.validated_data.get("context") or None,
            "started_at": now,
            "guideline_version_id": stubs.GUIDELINE_ID,
            "guideline_sequence": stubs.GUIDELINE_SEQUENCE,
            "progress": _progress(batch, queued=accepted),
        }
        return Response(BatchSerializer(started).data, status=status.HTTP_202_ACCEPTED)


class BatchCancelView(APIView):
    @extend_schema(
        request=None,
        responses={
            200: BatchSerializer,
            403: NOT_OWNER,
            404: NOT_FOUND,
            409: error_response(
                "BATCH_NOT_STARTED (still a draft) or BATCH_NOT_CANCELLABLE "
                "(completed or already cancelling)."
            ),
        },
    )
    def post(self, request, batch_id):
        """Queued and waiting photos are cancelled at once; running photos finish."""
        batch = find_own_batch(request, batch_id)
        if batch["status"] == "draft":
            raise Conflict("BATCH_NOT_STARTED", "A draft batch has nothing to cancel.")
        if batch["status"] in ("completed", "cancelling"):
            raise Conflict("BATCH_NOT_CANCELLABLE", "This batch has nothing left to cancel.")
        progress = batch["progress"]
        cancelled = {
            **batch,
            "status": "cancelling" if progress["processing"] else "completed",
            "progress": _progress(
                batch, queued=0, cancelled=progress["cancelled"] + progress["queued"]
            ),
        }
        return Response(BatchSerializer(cancelled).data)


class BatchRetryFailuresView(APIView):
    @extend_schema(
        request=None,
        responses={
            202: BatchSerializer,
            403: NOT_OWNER,
            404: NOT_FOUND,
            409: error_response(
                "BATCH_NOT_STARTED, BATCH_CANCELLING, or NOTHING_TO_RETRY "
                "(no failed photo can be retried)."
            ),
        },
    )
    def post(self, request, batch_id):
        """Send the retryable failed photos back through the fair rotation."""
        batch = find_own_batch(request, batch_id)
        if batch["status"] == "draft":
            raise Conflict("BATCH_NOT_STARTED", "A draft batch has no failed photos.")
        if batch["status"] == "cancelling":
            raise Conflict("BATCH_CANCELLING", "Wait for the cancel to finish first.")
        retryable = sum(
            1
            for p in stubs.BATCH_PHOTOS.get(batch["id"], [])
            if p["status"] == AnalysisRun.Status.FAILED and p["can_retry"]
        )
        if retryable == 0:
            raise Conflict("NOTHING_TO_RETRY", "No failed photo in this batch can be retried.")
        retried = {
            **batch,
            "status": "processing",
            "finished_at": None,
            "progress": _progress(
                batch,
                queued=batch["progress"]["queued"] + retryable,
                failed=batch["progress"]["failed"] - retryable,
            ),
        }
        return Response(BatchSerializer(retried).data, status=status.HTTP_202_ACCEPTED)
