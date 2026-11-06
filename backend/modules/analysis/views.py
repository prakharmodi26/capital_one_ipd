from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from modules.analysis.serializers import (
    AnalysisRunSerializer,
    AttemptSerializer,
    RunStatusSerializer,
)
from shared import stubs
from shared.api.error_schema import error_response
from shared.api.exceptions import Conflict

NOT_FOUND = error_response("NOT_FOUND")


def find_run(run_id):
    run = next((r for r in stubs.RUNS if r["id"] == run_id), None)
    if run is None:
        raise NotFound()
    return run


class AnalysisRunDetailView(APIView):
    @extend_schema(responses={200: AnalysisRunSerializer, 404: NOT_FOUND})
    def get(self, request, run_id):
        return Response(AnalysisRunSerializer(find_run(run_id)).data)


class AnalysisRunStatusView(APIView):
    @extend_schema(responses={200: RunStatusSerializer, 404: NOT_FOUND})
    def get(self, request, run_id):
        return Response(RunStatusSerializer(find_run(run_id)).data)


class AnalysisRunAttemptsView(ListAPIView):
    """Every try of a run, oldest first. Admins also see the model request id and raw replies."""

    serializer_class = AttemptSerializer

    def get_queryset(self):
        return stubs.ATTEMPTS[find_run(self.kwargs["run_id"])["id"]]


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
        run = find_run(run_id)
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
