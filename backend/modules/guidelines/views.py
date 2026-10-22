from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from modules.guidelines import services
from modules.guidelines.serializers import GuidelineSaveSerializer, GuidelineVersionSerializer
from shared.api.stub_auth import IsAdminRole


class ActiveGuidelineView(APIView):
    @extend_schema(responses=GuidelineVersionSerializer)
    def get(self, request):
        return Response(GuidelineVersionSerializer(services.active_version()).data)


class GuidelineVersionListCreateView(ListAPIView):
    serializer_class = GuidelineVersionSerializer

    def get_queryset(self):
        return services.versions()

    def get_permissions(self):
        return [IsAdminRole()] if self.request.method == "POST" else super().get_permissions()

    @extend_schema(request=GuidelineSaveSerializer, responses={201: GuidelineVersionSerializer})
    def post(self, request):
        data = GuidelineSaveSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        version = services.save_version(
            **data.validated_data, actor=services.resolve_guideline_actor(request.user)
        )
        return Response(GuidelineVersionSerializer(version).data, status=status.HTTP_201_CREATED)


class GuidelineVersionDetailView(APIView):
    @extend_schema(responses=GuidelineVersionSerializer)
    def get(self, request, version_id):
        version = get_object_or_404(services.versions(), pk=version_id)
        return Response(GuidelineVersionSerializer(version).data)


class GuidelineActivateView(APIView):
    permission_classes = [IsAdminRole]

    @extend_schema(request=None, responses=GuidelineVersionSerializer)
    def post(self, request, version_id):
        version = services.activate_version(
            version_id, actor=services.resolve_guideline_actor(request.user)
        )
        return Response(GuidelineVersionSerializer(version).data)
