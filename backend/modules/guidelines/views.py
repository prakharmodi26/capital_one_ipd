from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from modules.guidelines import services
from modules.guidelines.serializers import (
    GuidelineActivateSerializer,
    GuidelineSaveSerializer,
    GuidelineVersionSerializer,
)
from shared.api.auth import IsAdminRole, IsAdminRoleForUnsafeMethods


class ActiveGuidelineView(APIView):
    @extend_schema(responses=GuidelineVersionSerializer)
    def get(self, request):
        return Response(GuidelineVersionSerializer(services.active_version()).data)


class GuidelineVersionListCreateView(ListAPIView):
    serializer_class = GuidelineVersionSerializer
    permission_classes = [IsAdminRoleForUnsafeMethods]

    def get_queryset(self):
        return services.versions()

    @extend_schema(request=GuidelineSaveSerializer, responses={201: GuidelineVersionSerializer})
    def post(self, request):
        data = GuidelineSaveSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        version = services.save_version(**data.validated_data, actor=request.user)
        return Response(GuidelineVersionSerializer(version).data, status=status.HTTP_201_CREATED)


class GuidelineVersionDetailView(APIView):
    @extend_schema(responses=GuidelineVersionSerializer)
    def get(self, request, version_id):
        version = get_object_or_404(services.versions(), pk=version_id)
        return Response(GuidelineVersionSerializer(version).data)


class GuidelineActivateView(APIView):
    permission_classes = [IsAdminRole]

    @extend_schema(request=GuidelineActivateSerializer, responses=GuidelineVersionSerializer)
    def post(self, request, version_id):
        data = GuidelineActivateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        version = services.activate_version(version_id, actor=request.user, **data.validated_data)
        return Response(GuidelineVersionSerializer(version).data)
