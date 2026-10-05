import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from modules.analysis.models import Verdict
from shared.models import AppendOnlyModel


class ReviewEvent(AppendOnlyModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    analysis_run = models.ForeignKey(
        "analysis.AnalysisRun", on_delete=models.PROTECT, related_name="review_events"
    )
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    username_snapshot = models.CharField(max_length=64)
    role_snapshot = models.CharField(max_length=10)
    previous_verdict = models.CharField(max_length=16, choices=Verdict.choices)
    new_verdict = models.CharField(max_length=16, choices=Verdict.choices)
    comment = models.TextField()
    expected_version = models.PositiveIntegerField()
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["created_at"]
