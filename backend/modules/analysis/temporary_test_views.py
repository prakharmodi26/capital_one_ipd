from django.core.files.uploadhandler import MemoryFileUploadHandler
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from modules.analysis import temporary_tests
from shared.api.auth import IsAdminRole
from shared.api.error_schema import error_response
from shared.api.exceptions import PayloadTooLarge
from shared.model_cap import CallOrigin
from shared.vision import QwenAdapter


class TestInput(serializers.Serializer):
    markdown = serializers.CharField(max_length=100_000, allow_blank=True)
    file = serializers.FileField()
    # Optional JSON text: the card to test with. Without it, a saved card for this text is used.
    answer_card = serializers.JSONField(required=False, binary=True)


class ChatInput(serializers.Serializer):
    context = serializers.CharField(max_length=2_000_000)
    messages = serializers.CharField(max_length=100_000)
    file = serializers.FileField()


class TestOutput(serializers.Serializer):
    analysis = serializers.JSONField()
    context = serializers.CharField()


class ChatOutput(serializers.Serializer):
    answer = serializers.CharField()


class MemoryOnlyUpload(MemoryFileUploadHandler):
    """Bound uploads in memory so temporary images never spill onto disk."""

    def handle_raw_input(self, *args, **kwargs):
        self.activated = True
        self.received = 0

    def receive_data_chunk(self, raw_data, start):
        self.received += len(raw_data)
        if self.received > temporary_tests.MAX_IMAGE_BYTES:
            raise PayloadTooLarge()
        return super().receive_data_chunk(raw_data, start)


class TemporaryTestView(APIView):
    permission_classes = [IsAdminRole]
    parser_classes = [MultiPartParser]

    def initialize_request(self, request, *args, **kwargs):
        request.upload_handlers = [MemoryOnlyUpload(request)]
        return super().initialize_request(request, *args, **kwargs)

    @extend_schema(
        request=TestInput,
        responses={
            200: TestOutput,
            409: error_response(
                "NO_ANSWER_CARD: no answer card was sent and no saved version has one for "
                "this text. Add its rules first. ANSWER_CARD_OUTDATED: the supplied card is "
                "in an older format."
            ),
            503: error_response(
                "MODEL_BUSY: every model-call slot stayed taken for the whole wait. "
                "Carries a Retry-After header."
            ),
        },
    )
    def post(self, request):
        serializer = TestInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        card, source = temporary_tests.resolve_card(data["markdown"], data.get("answer_card"))
        return Response(
            temporary_tests.analyze(
                actor=request.user.id,
                markdown=data["markdown"],
                upload=data["file"],
                adapter=QwenAdapter(CallOrigin.GUIDELINE_TEST),
                card=card,
                card_source=source,
            ),
            headers={"Cache-Control": "no-store"},
        )


class TemporaryTestChatView(TemporaryTestView):
    @extend_schema(
        request=ChatInput,
        responses={
            200: ChatOutput,
            503: error_response(
                "MODEL_BUSY: every model-call slot stayed taken for the whole wait. "
                "Carries a Retry-After header."
            ),
        },
    )
    def post(self, request):
        serializer = ChatInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        return Response(
            temporary_tests.chat(
                actor=request.user.id,
                context=data["context"],
                upload=data["file"],
                messages_json=data["messages"],
                adapter=QwenAdapter(CallOrigin.GUIDELINE_TEST),
            ),
            headers={"Cache-Control": "no-store"},
        )
