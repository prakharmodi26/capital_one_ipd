from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from modules.analysis.serializers import AnalysisRunSerializer, RunStatusSerializer
from shared import stubs


def find_run(run_id):
    run = next((r for r in stubs.RUNS if r["id"] == run_id), None)
    if run is None:
        raise NotFound()
    return run


class AnalysisRunDetailView(APIView):
    @extend_schema(responses=AnalysisRunSerializer)
    def get(self, request, run_id):
        return Response(AnalysisRunSerializer(find_run(run_id)).data)


class AnalysisRunStatusView(APIView):
    @extend_schema(responses=RunStatusSerializer)
    def get(self, request, run_id):
        return Response(RunStatusSerializer(find_run(run_id)).data)
