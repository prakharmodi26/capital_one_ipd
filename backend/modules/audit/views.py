from drf_spectacular.utils import extend_schema
from rest_framework.generics import ListAPIView

from modules.audit.models import AuditEvent
from modules.audit.serializers import AuditEventSerializer
from shared.api.auth import IsAdminRole


class AuditEventListView(ListAPIView):
    serializer_class = AuditEventSerializer
    permission_classes = [IsAdminRole]

    def get_queryset(self):
        return AuditEvent.objects.select_related("actor").order_by("-created_at", "-pk")

    @extend_schema(responses=AuditEventSerializer(many=True))
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)
