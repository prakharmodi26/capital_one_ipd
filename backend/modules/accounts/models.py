import uuid

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models
from django.utils import timezone


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, username, password=None, **extra):
        if not email or not username:
            raise ValueError("email and username are required")
        user = self.model(email=self.normalize_email(email).lower(), username=username, **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, username, password=None, **extra):
        extra.setdefault("role", User.Role.ADMIN)
        extra["is_superuser"] = True
        return self.create_user(email, username, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    class Role(models.TextChoices):
        USER = "user"
        ADMIN = "admin"

    class Status(models.TextChoices):
        ACTIVE = "active"
        DEACTIVATED = "deactivated"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    username = models.CharField(max_length=64, unique=True)
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.USER)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    deactivated_at = models.DateTimeField(null=True, blank=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username"]

    def __str__(self):
        return self.username

    @property
    def is_active(self):
        return self.status == self.Status.ACTIVE

    @property
    def is_admin(self):
        return self.role == self.Role.ADMIN

    @property
    def is_staff(self):
        return self.role == self.Role.ADMIN

    def save(self, *args, **kwargs):
        self.email = self.email.lower()
        if not self._state.adding:
            stored = (
                type(self).objects.filter(pk=self.pk).values_list("username", flat=True).first()
            )
            if stored is not None and stored != self.username:
                raise ValueError("username is immutable")
        super().save(*args, **kwargs)

    def deactivate(self):
        self.status = self.Status.DEACTIVATED
        self.deactivated_at = timezone.now()
        self.save(update_fields=["status", "deactivated_at"])
