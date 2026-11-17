import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from shared.models import AppendOnlyModel


class AuditEventQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValueError("AuditEvent is append-only")

    def delete(self):
        raise ValueError("AuditEvent is append-only")

    def bulk_create(self, objs, **kwargs):
        if kwargs.get("update_conflicts"):
            raise ValueError("AuditEvent is append-only")
        return super().bulk_create(objs, **kwargs)


AuditEventManager = models.Manager.from_queryset(AuditEventQuerySet)


class AuditEvent(AppendOnlyModel):
    """Administrative and security event. Metadata must be safe: no secrets or payloads."""

    objects = AuditEventManager()

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+"
    )
    action = models.CharField(max_length=64)
    target_type = models.CharField(max_length=64)
    target_id = models.CharField(max_length=64, blank=True)
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    correlation_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["-created_at"]
