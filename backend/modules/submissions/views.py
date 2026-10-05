import io
from uuid import uuid4

from django.http import FileResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, UnsupportedMediaType
from rest_framework.generics import ListAPIView
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from modules.analysis.serializers import AnalysisRunSerializer
from modules.submissions.serializers import (
    HistoryFilterSerializer,
    SubmissionAcceptedSerializer,
    SubmissionCreateSerializer,
    SubmissionSerializer,
)
from shared import stubs
from shared.api.exceptions import PayloadTooLarge

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
ALLOWED_TYPES = {"image/jpeg", "image/png"}


def find_submission(submission_id):
    sub = next((s for s in stubs.SUBMISSIONS if s["id"] == submission_id), None)
    if sub is None:
        raise NotFound()
    return sub


class SubmissionListCreateView(ListAPIView):
    serializer_class = SubmissionSerializer
    parser_classes = [MultiPartParser, FormParser]

    def get_queryset(self):
        return stubs.SUBMISSIONS

    @extend_schema(
        request=SubmissionCreateSerializer, responses={202: SubmissionAcceptedSerializer}
    )
    def post(self, request):
        data = SubmissionCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        upload = data.validated_data["file"]
        if upload.content_type not in ALLOWED_TYPES:
            raise UnsupportedMediaType(upload.content_type)
        if upload.size > MAX_UPLOAD_BYTES:
            raise PayloadTooLarge()
        accepted = {"submission_id": uuid4(), "run_id": uuid4(), "status": "queued"}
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


class SubmissionDownloadView(APIView):
    @extend_schema(responses={(200, "image/png"): OpenApiTypes.BINARY})
    def get(self, request, submission_id):
        find_submission(submission_id)
        return FileResponse(io.BytesIO(stubs.PNG_BYTES), content_type="image/png")


class HistoryView(ListAPIView):
    serializer_class = SubmissionSerializer

    def get_queryset(self):
        filters = HistoryFilterSerializer(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        wanted = filters.validated_data.get("status")
        return [s for s in stubs.SUBMISSIONS if wanted in (None, s["status"])]
