"""The analysis run endpoints. Every run is read from the database."""

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from modules.analysis import presenters, services
from modules.analysis.models import AnalysisAttempt, AnalysisRun
from modules.analysis.serializers import (
    AnalysisRunSerializer,
    AttemptSerializer,
    RunStatusSerializer,
)
from shared.api.error_schema import error_response
from shared.api.upload_throttle import LIVE, enforce_upload_limit

NOT_FOUND = error_response("NOT_FOUND")


def find_run(run_id):
    """The run as a dict in the contract shape, or 404."""
    run = (
        AnalysisRun.objects.select_related("guideline_version")
        .defer("guideline_version__markdown", "guideline_version__parsed_definition")
        .filter(pk=run_id)
        .first()
    )
    if run is None:
        raise NotFound()
    return presenters.run_detail(run)


class AnalysisRunDetailView(APIView):
    @extend_schema(responses={200: AnalysisRunSerializer, 404: NOT_FOUND})
    def get(self, request, run_id):
        return Response(AnalysisRunSerializer(find_run(run_id)).data)


class AnalysisRunStatusView(APIView):
    @extend_schema(responses={200: RunStatusSerializer, 404: NOT_FOUND})
    def get(self, request, run_id):
        run = AnalysisRun.objects.filter(pk=run_id).first()
        if run is None:
            raise NotFound()
        return Response(RunStatusSerializer(presenters.run_status(run)).data)


class AnalysisRunAttemptsView(ListAPIView):
    """Every try of a run, oldest first. Admins also see the model request id and raw replies."""

    serializer_class = AttemptSerializer

    def get_queryset(self):
        run_id = self.kwargs["run_id"]
        if not AnalysisRun.objects.filter(pk=run_id).exists():
            raise NotFound()
        return AnalysisAttempt.objects.filter(analysis_run_id=run_id)  # by attempt_number

    def list(self, request, *args, **kwargs):
        page = self.paginate_queryset(self.get_queryset())
        admin = request.user.is_admin
        if admin and any(a.raw_replies or a.raw_card_reply or a.raw_summary_reply for a in page):
            services.audit_raw_reply_access(
                request.user, self.kwargs["run_id"], [a.attempt_number for a in page]
            )
        page = [presenters.attempt_data(a, with_raw=admin) for a in page]
        return self.get_paginated_response(self.get_serializer(page, many=True).data)


class AnalysisRunRetryView(APIView):
    @extend_schema(
        request=None,
        responses={
            202: RunStatusSerializer,
            403: error_response("FORBIDDEN: only the photo's uploader or an admin may retry."),
            404: NOT_FOUND,
            409: error_response(
                "RUN_NOT_FAILED (not failed, or already retried), or BATCH_CANCELLING "
                "(the photo's batch is cancelling)."
            ),
            429: error_response("RATE_LIMITED, with a Retry-After header (live upload limit)."),
        },
    )
    def post(self, request, run_id):
        """Put one failed run back on the live queue with its original pinned versions."""
        enforce_upload_limit(request.user, LIVE)
        run = services.retry_run(run_id, actor=request.user)
        return Response(
            RunStatusSerializer(presenters.run_status(run)).data, status=status.HTTP_202_ACCEPTED
        )
