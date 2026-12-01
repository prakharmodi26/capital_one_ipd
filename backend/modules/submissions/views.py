import io

from django.http import FileResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.generics import ListAPIView
from rest_framework.negotiation import DefaultContentNegotiation
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from modules.analysis import presenters as run_presenters
from modules.analysis.models import AnalysisRun
from modules.analysis.serializers import AnalysisRunSerializer
from modules.submissions import presenters, queries, services
from modules.submissions.models import Submission
from modules.submissions.serializers import (
    HistoryFilterSerializer,
    SubmissionAcceptedSerializer,
    SubmissionCreateSerializer,
    SubmissionSerializer,
)
from shared.api.error_schema import error_response
from shared.api.upload_throttle import LIVE, enforce_upload_limit
from shared.storage import StoredObjectMissing


class SubmissionListView(ListAPIView):
    """A list of submissions read from the database and shown in the contract's shape."""

    def list(self, request, *args, **kwargs):
        page = self.paginate_queryset(self.get_queryset())
        rows = [presenters.submission_data(submission) for submission in page]
        return self.get_paginated_response(self.get_serializer(rows, many=True).data)


class SubmissionListCreateView(SubmissionListView):
    serializer_class = SubmissionSerializer
    parser_classes = [MultiPartParser, FormParser]

    def get_queryset(self):
        return queries.started_submissions()

    @extend_schema(
        request=SubmissionCreateSerializer,
        responses={
            202: SubmissionAcceptedSerializer,
            409: error_response(
                "NO_ACTIVE_GUIDELINE, NO_ANSWER_CARD (the active guideline version has "
                "no answer card), or ANSWER_CARD_OUTDATED (the card is in an older format)."
            ),
            413: error_response("PAYLOAD_TOO_LARGE: the photo is over 20 MB."),
            415: error_response("UNSUPPORTED_MEDIA_TYPE: not a real JPEG or PNG."),
            429: error_response("RATE_LIMITED, with a Retry-After header (30 per minute)."),
        },
    )
    def post(self, request):
        enforce_upload_limit(request.user, LIVE)
        data = SubmissionCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        submission, run = services.create_live_submission(
            upload=data.validated_data["file"],
            actor=request.user,
            context=data.validated_data.get("context", ""),
        )
        accepted = {"submission_id": submission.pk, "run_id": run.pk, "status": run.status}
        return Response(
            SubmissionAcceptedSerializer(accepted).data, status=status.HTTP_202_ACCEPTED
        )


class SubmissionDetailView(APIView):
    @extend_schema(responses=SubmissionSerializer)
    def get(self, request, submission_id):
        submission = queries.submissions().filter(pk=submission_id).first()
        if submission is None:
            raise NotFound()
        return Response(SubmissionSerializer(presenters.submission_data(submission)).data)


class SubmissionRunsView(ListAPIView):
    """Every run of one photo, newest first, each in the shape of `GET /analysis-runs/{id}`."""

    serializer_class = AnalysisRunSerializer

    def get_queryset(self):
        submission_id = self.kwargs["submission_id"]
        if not Submission.objects.filter(pk=submission_id).exists():
            raise NotFound()
        return (
            AnalysisRun.objects.filter(submission_id=submission_id)
            .select_related("guideline_version")
            .defer("guideline_version__markdown", "guideline_version__parsed_definition")
            .order_by("-created_at", "-id")
        )

    def list(self, request, *args, **kwargs):
        page = self.paginate_queryset(self.get_queryset())
        rows = [run_presenters.run_detail(run) for run in page]
        return self.get_paginated_response(self.get_serializer(rows, many=True).data)


class AnyAcceptNegotiation(DefaultContentNegotiation):
    """The download answers with the image itself, whatever the client asked for.

    DRF would otherwise refuse `Accept: image/jpeg` with 406 before the view runs,
    because its renderers only produce JSON. Errors are still sent as JSON.
    """

    def select_renderer(self, request, renderers, format_suffix=None):
        return renderers[0], renderers[0].media_type


class SubmissionDownloadView(APIView):
    content_negotiation_class = AnyAcceptNegotiation

    @extend_schema(
        responses={
            (200, "image/jpeg"): OpenApiTypes.BINARY,
            (200, "image/png"): OpenApiTypes.BINARY,
        }
    )
    def get(self, request, submission_id):
        submission = (
            Submission.objects.select_related("image_blob").filter(pk=submission_id).first()
        )
        if submission is None:
            raise NotFound()
        try:
            stream = services.open_original(submission)
        except StoredObjectMissing:
            raise NotFound() from None
        # Streamed through Django: the browser never sees the bucket or the key.
        return FileResponse(
            stream,
            content_type=submission.image_blob.mime_type,
            as_attachment=True,
            filename=submission.original_filename,
        )


class SubmissionThumbnailView(APIView):
    content_negotiation_class = AnyAcceptNegotiation

    @extend_schema(
        responses={
            (200, "image/jpeg"): OpenApiTypes.BINARY,
            404: error_response(
                "NOT_FOUND: no such submission, or its photo is gone from storage."
            ),
        }
    )
    def get(self, request, submission_id):
        """The display thumbnail (about 320 px, no metadata), shown inline."""
        submission = (
            Submission.objects.select_related("image_blob").filter(pk=submission_id).first()
        )
        if submission is None:
            raise NotFound()
        try:
            thumbnail = services.thumbnail_of(submission)
        except StoredObjectMissing:
            raise NotFound() from None
        return FileResponse(io.BytesIO(thumbnail), content_type="image/jpeg")


@extend_schema_view(get=extend_schema(parameters=[HistoryFilterSerializer]))
class HistoryView(SubmissionListView):
    """Every started photo, newest first. All filters are optional and combine with AND."""

    serializer_class = SubmissionSerializer

    def get_queryset(self):
        filters = HistoryFilterSerializer(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        return queries.history(filters.validated_data)
