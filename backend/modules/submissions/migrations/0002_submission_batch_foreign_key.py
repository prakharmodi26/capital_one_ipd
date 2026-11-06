"""Turn `Submission.batch_id` (a plain UUID waiting for the Batch table) into a foreign key.

The column keeps its name and its values, so nothing is dropped and recreated.
"""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("batches", "0001_initial"),
        ("submissions", "0001_initial"),
    ]

    operations = [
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
