"""The batch endpoints (ADR 0014, `docs/API_CONTRACT.md`).

Everyone signed in can read every batch. Creating a batch is open to everyone; uploading into
one, starting, cancelling and retrying its failed photos need the batch's creator or an admin.
The rules live in `services.py`; these views only parse, call and serialize.
"""

from django.db.models import CharField, Value
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import status
from rest_framework.generics import ListAPIView
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from modules.batches import presenters, services, state
from modules.batches.models import RejectedBatchItem
from modules.batches.serializers import (
    BatchCreateSerializer,
    BatchFilterSerializer,
    BatchPhotoSerializer,
    BatchSerializer,
    BatchStartSerializer,
    BatchUploadSerializer,
)
from modules.submissions.models import Submission
from shared.api.error_schema import error_response
from shared.api.upload_throttle import BATCH, enforce_upload_limit

NOT_OWNER = error_response("FORBIDDEN: only the batch creator or an admin may do this.")
NOT_FOUND = error_response("NOT_FOUND")
RATE_LIMITED = error_response("RATE_LIMITED, with a Retry-After header.")


def batch_response(batch, *, status_code=status.HTTP_200_OK):
    """The batch as the contract shows it, with its progress."""
    return Response(BatchSerializer(presenters.batches_data([batch])[0]).data, status=status_code)


def acting_batch(request, batch_id):
    """The batch, if the caller may change it: 404 when unknown, 403 for anyone else."""
    batch = state.find_batch(batch_id)
    services.ensure_can_act(batch, request.user)
    return batch


@extend_schema_view(get=extend_schema(parameters=[BatchFilterSerializer]))
class BatchListCreateView(ListAPIView):
    """Batches newest first. Filters: `created_by` (a user id) and `status`."""

    serializer_class = BatchSerializer

    def get_queryset(self):
        filters = BatchFilterSerializer(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        want = filters.validated_data
        queryset = state.batches()
        if "created_by" in want:
            queryset = queryset.filter(created_by_id=want["created_by"])
        if "status" in want:
            queryset = queryset.filter(status=want["status"])
        return queryset

    def list(self, request, *args, **kwargs):
        page = self.paginate_queryset(self.get_queryset())
        return self.get_paginated_response(
            self.get_serializer(presenters.batches_data(page), many=True).data
        )

    @extend_schema(request=BatchCreateSerializer, responses={201: BatchSerializer})
    def post(self, request):
        data = BatchCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        batch = services.create_batch(actor=request.user, name=data.validated_data.get("name"))
        return batch_response(state.find_batch(batch.pk), status_code=status.HTTP_201_CREATED)


class BatchDetailView(APIView):
    @extend_schema(responses={200: BatchSerializer, 404: NOT_FOUND})
    def get(self, request, batch_id):
        return batch_response(state.find_batch(batch_id))


class BatchPhotosView(ListAPIView):
    """The batch's photos in upload order: accepted ones with their run, and rejected files."""

    serializer_class = BatchPhotoSerializer

    def get_queryset(self):
        batch = state.find_batch(self.kwargs["batch_id"])
        kind = CharField()
        accepted = Submission.objects.filter(batch=batch).values(
            "id", "created_at", kind=Value("accepted", output_field=kind)
        )
        rejected = RejectedBatchItem.objects.filter(batch=batch).values(
            "id", "created_at", kind=Value("rejected", output_field=kind)
        )
        return accepted.union(rejected, all=True).order_by("created_at", "id")

    def list(self, request, *args, **kwargs):
        page = self.paginate_queryset(self.get_queryset())
        return self.get_paginated_response(
            self.get_serializer(presenters.photos_data(page), many=True).data
        )


class BatchUploadView(APIView):
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        request=BatchUploadSerializer,
        responses={
            201: BatchPhotoSerializer,
            403: NOT_OWNER,
            404: NOT_FOUND,
            409: error_response("BATCH_NOT_DRAFT, or BATCH_FULL at BATCH_MAX_PHOTOS records."),
            429: RATE_LIMITED,
            503: error_response("STORAGE_UNAVAILABLE"),
        },
    )
    def post(self, request, batch_id):
        """Send one photo. A bad file is not an error: it is recorded as a rejected photo."""
        enforce_upload_limit(request.user, BATCH)
        acting_batch(request, batch_id)
        upload = BatchUploadSerializer(data=request.data)
        upload.is_valid(raise_exception=True)
        item = services.add_photo(
            batch_id=batch_id, upload=upload.validated_data["file"], actor=request.user
        )
        return Response(
            BatchPhotoSerializer(presenters.photo_data(item)).data,
            status=status.HTTP_201_CREATED,
        )


class BatchStartView(APIView):
    @extend_schema(
        request=BatchStartSerializer,
        responses={
            202: BatchSerializer,
            403: NOT_OWNER,
            404: NOT_FOUND,
            409: error_response(
                "BATCH_NOT_DRAFT, BATCH_EMPTY (no accepted photos), NO_ACTIVE_GUIDELINE, "
                "NO_ANSWER_CARD (the active guideline version has no answer card), or "
                "ANSWER_CARD_OUTDATED (the card is in an older format)."
            ),
        },
    )
    def post(self, request, batch_id):
        """Pin the active guideline, lock the photos and queue every accepted photo."""
        acting_batch(request, batch_id)
        data = BatchStartSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        batch = services.start_batch(
            batch_id=batch_id, actor=request.user, context=data.validated_data.get("context", "")
        )
        return batch_response(batch, status_code=status.HTTP_202_ACCEPTED)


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
        acting_batch(request, batch_id)
        return batch_response(services.cancel_batch(batch_id=batch_id, actor=request.user))


class BatchRetryFailuresView(APIView):
    @extend_schema(
        request=None,
        responses={
            202: BatchSerializer,
            403: NOT_OWNER,
            404: NOT_FOUND,
            409: error_response(
                "BATCH_NOT_STARTED, BATCH_CANCELLING, or NOTHING_TO_RETRY "
                "(the batch has no failed photos)."
            ),
        },
    )
    def post(self, request, batch_id):
        """Send every failed photo back through the fair rotation, whatever its can_retry."""
        acting_batch(request, batch_id)
        batch = services.retry_failures(batch_id=batch_id, actor=request.user)
        return batch_response(batch, status_code=status.HTTP_202_ACCEPTED)
