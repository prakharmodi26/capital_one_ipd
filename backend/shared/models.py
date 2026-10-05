from django.db import models


class AppendOnlyModel(models.Model):
    """A row that can be created but never edited or deleted through the ORM.

    This guards model-level writes only; bulk queryset update()/delete() bypass it.
    """

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError(f"{type(self).__name__} is append-only")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError(f"{type(self).__name__} is append-only")
