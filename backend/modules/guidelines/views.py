from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from modules.guidelines import answer_cards, services
from modules.guidelines.serializers import (
    AnswerCardGenerationSerializer,
    AnswerCardStartSerializer,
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


class AnswerCardStartView(APIView):
    """Start compiling Markdown into an answer card. The work runs in a Celery worker."""

    permission_classes = [IsAdminRole]

    @extend_schema(
        request=AnswerCardStartSerializer, responses={202: AnswerCardGenerationSerializer}
    )
    def post(self, request):
        data = AnswerCardStartSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        generation = answer_cards.start(
            markdown=data.validated_data["markdown"], actor=request.user
        )
        return Response(
            AnswerCardGenerationSerializer(generation).data,
            status=status.HTTP_202_ACCEPTED,
            headers={"Cache-Control": "no-store"},
        )


class AnswerCardDetailView(APIView):
    """Poll one generation. Only the admin who started it can read it."""

    permission_classes = [IsAdminRole]

    @extend_schema(responses=AnswerCardGenerationSerializer)
    def get(self, request, generation_id):
        generation = answer_cards.get_for(generation_id, actor=request.user)
        return Response(
            AnswerCardGenerationSerializer(generation).data,
            headers={"Cache-Control": "no-store"},
        )
