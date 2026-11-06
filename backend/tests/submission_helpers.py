"""Build stored photos and their runs for the tests of the submission and history reads."""

from datetime import timedelta

from django.utils import timezone

from modules.accounts.models import User
from modules.analysis.models import AnalysisRun
from modules.batches.models import Batch
from modules.guidelines.models import GuidelineVersion
from modules.submissions.models import ImageBlob, Submission

Status = AnalysisRun.Status


class World:
    """Two uploaders, an admin, two guideline versions, and `add` for a photo with its runs."""

    PASSWORD = "pw-12345-xyz"

    def __init__(self):
        def user(name, role="user"):
            return User.objects.create_user(
                email=f"{name}@example.com", username=name, password=self.PASSWORD, role=role
            )

        self.ana, self.ben = user("ana"), user("ben")
        self.admin = user("root", role="admin")
        self.versions = [
            GuidelineVersion.objects.create(
                sequence=number,
                markdown="# G",
                content_hash="h" * 64,
                contract_version="1",
                created_by=self.ana,
            )
            for number in (1, 2)
        ]
        self.blob = ImageBlob.objects.create(
            sha256="a" * 64,
            original_key="originals/aa/a",
            mime_type="image/jpeg",
            size_bytes=10,
            width=1,
            height=1,
        )
        self.start = timezone.now() - timedelta(days=10)

    def add(
        self, name, *, day=0, owner=None, source="live", batch_id=None, runs=((Status.QUEUED, 0),)
    ):
        """A photo uploaded `day` days after `start`, with runs of (status, guideline index).

        A `batch_id` is the id of a batch that is created if it does not exist yet.
        """
        created = self.start + timedelta(days=day)
        if batch_id is not None:  # a batch id names a real batch, made on first use
            Batch.objects.get_or_create(
                pk=batch_id, defaults={"name": "Test batch", "created_by": owner or self.ana}
            )
        submission = Submission.objects.create(
            source=source,
            batch_id=batch_id,
            image_blob=self.blob,
            original_filename=name,
            uploaded_by=owner or self.ana,
            created_at=created,
        )
        for number, (status, version) in enumerate(runs):
            AnalysisRun.objects.create(
                submission=submission,
                status=status,
                guideline_version=self.versions[version],
                created_at=created + timedelta(minutes=number),
            )
        return submission
