import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from shared.models import AppendOnlyModel


class GuidelineVersion(AppendOnlyModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sequence = models.PositiveIntegerField(unique=True)
    markdown = models.TextField()
    parsed_definition = models.JSONField(null=True, blank=True)
    # The reviewed answer card saved with this text (modules/guidelines/cards.py).
    # Null for versions saved before cards existed.
    answer_card = models.JSONField(null=True, blank=True)
    content_hash = models.CharField(max_length=64)
    contract_version = models.CharField(max_length=32)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["-sequence"]


class ActiveGuideline(models.Model):
    """Singleton pointer to the active guideline version (always row id=1)."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1)
    guideline_version = models.ForeignKey(
        GuidelineVersion, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(id=1), name="active_guideline_singleton")
        ]


class GuidelineActivation(AppendOnlyModel):
    class Action(models.TextChoices):
        ACTIVATE = "activate"
        ROLLBACK = "rollback"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    guideline_version = models.ForeignKey(
        GuidelineVersion, on_delete=models.PROTECT, related_name="activations"
    )
    previous_version = models.ForeignKey(
        GuidelineVersion, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    action = models.CharField(max_length=10, choices=Action.choices)
    reason = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
