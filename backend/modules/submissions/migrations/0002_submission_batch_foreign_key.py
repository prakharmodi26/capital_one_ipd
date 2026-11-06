"""Turn `Submission.batch_id` (a plain UUID waiting for the Batch table) into a foreign key.

The column keeps its name and its values, so nothing is dropped and recreated. A value that
points at no batch could not become a foreign key, so each such id first gets a batch row of
its own: a started batch when one of its photos has a run (it keeps that run's guideline
version), otherwise a draft. Nothing created before the batch table can have such a value
(only fake data used batch ids), so this is a safeguard for databases filled by hand.
"""

import django.db.models.deletion
from django.db import migrations, models


def create_missing_batches(apps, schema_editor):
    Batch = apps.get_model("batches", "Batch")
    Submission = apps.get_model("submissions", "Submission")
    AnalysisRun = apps.get_model("analysis", "AnalysisRun")
    known = set(Batch.objects.values_list("pk", flat=True))
    orphan_ids = (
        Submission.objects.exclude(batch_id__isnull=True)
        .order_by()  # the default ordering would make `distinct` repeat an id per photo
        .values_list("batch_id", flat=True)
        .distinct()
    )
    for batch_id in orphan_ids:
        if batch_id in known:
            continue
        photos = Submission.objects.filter(batch_id=batch_id).order_by("created_at", "id")
        first = photos.first()
        run = AnalysisRun.objects.filter(submission__batch_id=batch_id).order_by("created_at").first()
        Batch.objects.create(
            pk=batch_id,
            name="Imported batch",
            created_by_id=first.uploaded_by_id,
            created_at=first.created_at,
            started_at=run.created_at if run else None,
            guideline_version_id=run.guideline_version_id if run else None,
        )


class Migration(migrations.Migration):

    dependencies = [
        ("analysis", "0002_initial"),
        ("batches", "0001_initial"),
        ("submissions", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(create_missing_batches, migrations.RunPython.noop),
        # Renaming the field first keeps the column and its values; the alter below renames
        # the column back to `batch_id` and adds the constraint.
        migrations.RenameField(model_name="submission", old_name="batch_id", new_name="batch"),
        migrations.AlterField(
            model_name="submission",
            name="batch",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="submissions",
                to="batches.batch",
            ),
        ),
    ]
