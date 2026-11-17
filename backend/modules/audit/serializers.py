from rest_framework import serializers

from modules.audit.models import AuditEvent


class AuditEventSerializer(serializers.ModelSerializer):
    actor_id = serializers.UUIDField(read_only=True, allow_null=True)
    actor_username = serializers.CharField(source="actor.username", read_only=True, allow_null=True)

    class Meta:
        model = AuditEvent
        fields = [
            "id",
            "actor_id",
            "actor_username",
            "action",
            "target_type",
            "target_id",
            "before",
            "after",
            "correlation_id",
            "created_at",
        ]
