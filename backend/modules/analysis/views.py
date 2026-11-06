"""The analysis run endpoints.

A stored run is read from the database. The fixed stub runs of `shared/stubs.py` stay
readable under their own ids, because the stub submission, history and batch endpoints still
link to them (they get real data in their own changes).
"""

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied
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
from shared import stubs
from shared.api.error_schema import error_response
from shared.api.exceptions import Conflict

NOT_FOUND = error_response("NOT_FOUND")


def find_stub_run(run_id):
    run = next((r for r in stubs.RUNS if r["id"] == run_id), None)
    if run is None:
        raise NotFound()
    return run


def find_run(run_id):
    """The stored run as a dict in the contract shape, else the stub run of that id."""
    run = (
        AnalysisRun.objects.select_related("guideline_version")
        .defer("guideline_version__markdown", "guideline_version__parsed_definition")
        .filter(pk=run_id)
        .first()
    )
    return presenters.run_detail(run) if run else find_stub_run(run_id)


class AnalysisRunDetailView(APIView):
    @extend_schema(responses={200: AnalysisRunSerializer, 404: NOT_FOUND})
    def get(self, request, run_id):
        return Response(AnalysisRunSerializer(find_run(run_id)).data)


class AnalysisRunStatusView(APIView):
    @extend_schema(responses={200: RunStatusSerializer, 404: NOT_FOUND})
    def get(self, request, run_id):
        run = AnalysisRun.objects.filter(pk=run_id).first()
        data = presenters.run_status(run) if run else find_stub_run(run_id)
        return Response(RunStatusSerializer(data).data)


class AnalysisRunAttemptsView(ListAPIView):
    """Every try of a run, oldest first. Admins also see the model request id and raw replies."""

    serializer_class = AttemptSerializer

    def get_queryset(self):
        run_id = self.kwargs["run_id"]
        if AnalysisRun.objects.filter(pk=run_id).exists():
            return AnalysisAttempt.objects.filter(analysis_run_id=run_id)  # by attempt_number
        return stubs.ATTEMPTS[find_stub_run(run_id)["id"]]

    def list(self, request, *args, **kwargs):
        page = self.paginate_queryset(self.get_queryset())
        if page and isinstance(page[0], AnalysisAttempt):
            admin = request.user.is_admin
            if admin and any(a.raw_card_reply or a.raw_summary_reply for a in page):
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
        if not AnalysisRun.objects.filter(pk=run_id).exists():
            return self.retry_stub_run(request, run_id)
        # Stored photos are never in a batch yet; the batch change adds BATCH_CANCELLING here.
        run = services.retry_run(run_id, actor=request.user)
        return Response(
            RunStatusSerializer(presenters.run_status(run)).data, status=status.HTTP_202_ACCEPTED
        )

    def retry_stub_run(self, request, run_id):
        run = find_stub_run(run_id)
        submission = next(s for s in stubs.SUBMISSIONS if s["id"] == run["submission_id"])
        if not stubs.can_act_on(request.user, submission["uploaded_by"]):
            raise PermissionDenied()
        if run["status"] != "failed":
            raise Conflict("RUN_NOT_FAILED", "Only a failed run can be retried.")
        batch = next((b for b in stubs.BATCHES if b["id"] == submission["batch_id"]), None)
        if batch and batch["status"] == "cancelling":
            raise Conflict("BATCH_CANCELLING", "Wait for the batch's cancel to finish first.")
        queued = {
            **run,
            "status": "queued",
            "try_count": 0,
            "retry_at": None,
            **stubs.NO_FAILURE,
            "started_at": None,
            "finished_at": None,
        }
        return Response(RunStatusSerializer(queued).data, status=status.HTTP_202_ACCEPTED)
