"""Shared test tools for batches: users, a guideline with a card, and batches built straight in
the database (so scheduler and state tests do not go through HTTP)."""

import io
from datetime import timedelta
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.utils import timezone
from PIL import Image

from modules.accounts.models import User
from modules.analysis.models import AnalysisAttempt, AnalysisRun
from modules.analysis.tasks import run_analysis
from modules.batches.models import Batch
from modules.guidelines.models import ActiveGuideline, GuidelineVersion
from modules.submissions.models import ImageBlob, Submission
from shared.storage import get_storage
from tests.card_helpers import card_for

API = "/api/v1"
PASSWORD = "password-12345"
MARKDOWN = "# Photos\n- Use daylight."


def make_user(name: str, *, admin: bool = False) -> User:
    return User.objects.create_user(
        f"{name}@example.com", name, PASSWORD, role=User.Role.ADMIN if admin else User.Role.USER
    )


def client_for(user: User) -> Client:
    client = Client()
    client.force_login(user)
    return client


def png(size=(64, 48), color="white") -> bytes:
    output = io.BytesIO()
    Image.new("RGB", size, color).save(output, format="PNG")
    return output.getvalue()


def photo(name="a.png", data=None, content_type="image/png") -> dict:
    return {"file": SimpleUploadedFile(name, data if data is not None else png(), content_type)}


def ensure_guideline(*, card: bool = True, markdown: str = MARKDOWN) -> GuidelineVersion:
    """Make (or find) a guideline version and point the active pointer at it."""
    creator = User.objects.filter(username="guideline-admin").first() or make_user(
        "guideline-admin", admin=True
    )
    version = GuidelineVersion.objects.filter(markdown=markdown).first()
    if version is None:
        version = GuidelineVersion.objects.create(
            sequence=GuidelineVersion.objects.count() + 1,
            markdown=markdown,
            content_hash="h" * 64,
            contract_version="1",
            answer_card=card_for(markdown) if card else None,
            created_by=creator,
        )
    ActiveGuideline.objects.update_or_create(pk=1, defaults={"guideline_version": version})
    return version


def shared_blob() -> ImageBlob:
    """One stored photo that every test submission points at (a worker can really read it)."""
    blob = ImageBlob.objects.filter(sha256="b" * 64).first()
    if blob is None:
        key = "originals/test/shared.png"
        get_storage().put(key, png(), "image/png")
        blob = ImageBlob.objects.create(
            sha256="b" * 64,
            original_key=key,
            mime_type="image/png",
            size_bytes=1234,
            width=64,
            height=48,
        )
    return blob


def make_batch(
    owner: User,
    *,
    photos: int = 3,
    started: bool = True,
    name: str | None = None,
    started_ago: float = 0,
    context: str = "",
) -> tuple[Batch, list[AnalysisRun]]:
    """A batch with `photos` accepted photos. Started means a queued, unsent run for each.

    `started_ago` backdates the start (seconds), so tests can say which batch is older.
    """
    version = ensure_guideline()
    batch = Batch.objects.create(name=name or f"{owner.username}-batch", created_by=owner)
    submissions = [
        Submission.objects.create(
            source=Submission.Source.BATCH,
            batch=batch,
            image_blob=shared_blob(),
            original_filename=f"{batch.name}-{i + 1:02d}.png",
            uploaded_by=owner,
        )
        for i in range(photos)
    ]
    runs = []
    if started:
        Batch.objects.filter(pk=batch.pk).update(
            started_at=timezone.now() - timedelta(seconds=started_ago),
            guideline_version=version,
            context=context,
        )
        runs = [
            AnalysisRun.objects.create(submission=s, guideline_version=version, context=context)
            for s in submissions
        ]
    return Batch.objects.get(pk=batch.pk), runs


def set_status(run: AnalysisRun, status: str, **fields) -> AnalysisRun:
    """Put a run in a state a worker would have left it in (with an attempt once it was tried)."""
    now = timezone.now()
    extra = dict(fields)
    if status in ("succeeded", "failed", "cancelled"):
        extra.setdefault("finished_at", now)
    if status == "failed":
        extra.setdefault("error_code", "model_busy")
    if status in ("processing", "succeeded", "failed"):
        extra.setdefault("started_at", now)
        extra.setdefault("try_number", 1)
        if not AnalysisAttempt.objects.filter(analysis_run=run).exists():
            AnalysisAttempt.objects.create(
                analysis_run=run, attempt_number=1, outcome=AnalysisAttempt.Outcome.RUNNING
            )
    if status == "processing":
        extra.setdefault("claim_expires_at", now + timedelta(minutes=5))
    AnalysisRun.objects.filter(pk=run.pk).update(status=status, **extra)
    return AnalysisRun.objects.get(pk=run.pk)


def collect_sends():
    """Patch the queue so a test sees what was sent: a list of (run id, queue name)."""
    sent = []
    patcher = patch.object(
        run_analysis, "apply_async", side_effect=lambda args, queue: sent.append((args[0], queue))
    )
    patcher.start()
    return sent, patcher
