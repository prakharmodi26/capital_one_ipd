import io
from datetime import timedelta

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

from modules.analysis.serializers import AnalysisRunSerializer
from modules.submissions import services
from modules.submissions.models import Submission
from modules.submissions.serializers import (
    HistoryFilterSerializer,
    SubmissionAcceptedSerializer,
    SubmissionCreateSerializer,
    SubmissionSerializer,
)
from shared import stubs
from shared.api.error_schema import error_response
from shared.storage import StoredObjectMissing


def find_submission(submission_id):
    sub = next((s for s in stubs.SUBMISSIONS if s["id"] == submission_id), None)
    if sub is None:
        raise NotFound()
    return sub


def started_submissions():
    """Newest first. A photo in a draft batch has no run yet, so it is not in any list."""
    started = [s for s in stubs.SUBMISSIONS if s["latest_run_id"] is not None]
    return sorted(started, key=lambda s: s["created_at"], reverse=True)


def latest_guideline_id(submission):
    run = next(r for r in stubs.RUNS if r["id"] == submission["latest_run_id"])
    return run["provenance"]["guideline_version_id"]


class SubmissionListCreateView(ListAPIView):
    serializer_class = SubmissionSerializer
    parser_classes = [MultiPartParser, FormParser]

    def get_queryset(self):
        return started_submissions()

    @extend_schema(
        request=SubmissionCreateSerializer,
        responses={
            202: SubmissionAcceptedSerializer,
            409: error_response(
                "NO_ACTIVE_GUIDELINE, or NO_ANSWER_CARD (the active guideline version has "
                "no answer card)."
            ),
            413: error_response("PAYLOAD_TOO_LARGE: the photo is over 20 MB."),
            415: error_response("UNSUPPORTED_MEDIA_TYPE: not a real JPEG or PNG."),
            429: error_response("RATE_LIMITED, with a Retry-After header (30 per minute)."),
        },
    )
    def post(self, request):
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
        return Response(SubmissionSerializer(find_submission(submission_id)).data)


class SubmissionRunsView(ListAPIView):
    serializer_class = AnalysisRunSerializer

    def get_queryset(self):
        sub = find_submission(self.kwargs["submission_id"])
        return [r for r in stubs.RUNS if r["submission_id"] == sub["id"]]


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
            # Stub data stays readable until the read endpoints use the database (4.12).
            find_submission(submission_id)
            return FileResponse(io.BytesIO(stubs.PNG_BYTES), content_type="image/png")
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
            find_submission(submission_id)  # stub data stays readable (see the download view)
            return FileResponse(io.BytesIO(stubs.thumbnail_bytes()), content_type="image/jpeg")
        try:
            thumbnail = services.thumbnail_of(submission)
        except StoredObjectMissing:
            raise NotFound() from None
        return FileResponse(io.BytesIO(thumbnail), content_type="image/jpeg")


@extend_schema_view(get=extend_schema(parameters=[HistoryFilterSerializer]))
class HistoryView(ListAPIView):
    """Every started photo, newest first. All filters are optional and combine with AND."""

    serializer_class = SubmissionSerializer

    def get_queryset(self):
        filters = HistoryFilterSerializer(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        want = filters.validated_data
        needle = want.get("filename", "").lower()
        return [
            s
            for s in started_submissions()
            if needle in s["original_filename"].lower()
            and want.get("status") in (None, s["status"])
            and want.get("uploaded_by") in (None, s["uploaded_by"]["id"])
            and want.get("batch_id") in (None, s["batch_id"])
            and want.get("guideline_version_id") in (None, latest_guideline_id(s))
            and want.get("source") in (None, s["source"])
            and s["created_at"] >= want.get("created_from", s["created_at"])
            and s["created_at"] < want.get("created_to", s["created_at"] + timedelta(seconds=1))
        ]
