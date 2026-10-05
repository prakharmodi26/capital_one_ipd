from datetime import UTC, datetime
from uuid import uuid4

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from modules.guidelines.serializers import GuidelineSaveSerializer, GuidelineVersionSerializer
from shared import stubs
from shared.api.exceptions import Conflict
from shared.api.stub_auth import IsAdminRole


class ActiveGuidelineView(APIView):
    @extend_schema(responses=GuidelineVersionSerializer)
    def get(self, request):
        return Response(GuidelineVersionSerializer(stubs.GUIDELINE).data)


class GuidelineVersionListCreateView(ListAPIView):
    serializer_class = GuidelineVersionSerializer

    def get_queryset(self):
        return [stubs.GUIDELINE]

    def get_permissions(self):
        return [IsAdminRole()] if self.request.method == "POST" else super().get_permissions()

    @extend_schema(request=GuidelineSaveSerializer, responses={201: GuidelineVersionSerializer})
    def post(self, request):
        data = GuidelineSaveSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        if data.validated_data["expected_sequence"] != stubs.GUIDELINE["sequence"]:
            raise Conflict("GUIDELINE_CONFLICT", "The guideline changed after you opened it.")
        new = {
            **stubs.GUIDELINE,
            "id": uuid4(),
            "sequence": stubs.GUIDELINE["sequence"] + 1,
            "markdown": data.validated_data["markdown"],
            "created_by": request.user.username,
            "created_at": datetime.now(UTC),
            "is_active": True,
        }
        return Response(GuidelineVersionSerializer(new).data, status=status.HTTP_201_CREATED)


class GuidelineVersionDetailView(APIView):
    @extend_schema(responses=GuidelineVersionSerializer)
    def get(self, request, version_id):
        if version_id != stubs.GUIDELINE_ID:
            raise NotFound()
        return Response(GuidelineVersionSerializer(stubs.GUIDELINE).data)


class GuidelineActivateView(APIView):
    permission_classes = [IsAdminRole]

    @extend_schema(request=None, responses=GuidelineVersionSerializer)
    def post(self, request, version_id):
        if version_id != stubs.GUIDELINE_ID:
            raise NotFound()
        return Response(GuidelineVersionSerializer(stubs.GUIDELINE).data)
