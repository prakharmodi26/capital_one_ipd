import uuid

import pytest
from django.contrib.auth import authenticate, get_user_model
from django.db import IntegrityError, transaction

User = get_user_model()
pytestmark = pytest.mark.django_db


def make(email="a@example.com", username="alice", **kw):
    return User.objects.create_user(email=email, username=username, password="pw-12345-xyz", **kw)


def test_user_has_uuid_pk_and_defaults_to_active_regular_user():
    user = make()
    assert isinstance(user.pk, uuid.UUID)
    assert user.role == User.Role.USER
    assert user.is_active and not user.is_staff


def test_email_is_normalized_to_lowercase():
    assert make(email="Alice@Example.COM").email == "alice@example.com"


def test_email_uniqueness_is_case_insensitive():
    make(email="a@example.com")
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create_user(email="A@EXAMPLE.com", username="other", password="pw-12345-xyz")


def test_username_must_be_unique():
    make()
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create_user(email="b@example.com", username="alice", password="pw-12345-xyz")


def test_username_is_immutable():
    user = make()
    user.username = "renamed"
    with pytest.raises(ValueError):
        user.save()


def test_passwords_use_argon2():
    assert make().password.startswith("argon2$")


def test_admin_role_grants_staff_flag():
    admin = make(email="root@example.com", username="root", role=User.Role.ADMIN)
    assert admin.is_staff


def test_deactivated_user_is_inactive_and_cannot_authenticate():
    user = make()
    user.deactivate()
    user.refresh_from_db()
    assert not user.is_active and user.deactivated_at is not None
    assert authenticate(username="a@example.com", password="pw-12345-xyz") is None


def test_create_superuser_is_admin():
    root = User.objects.create_superuser(
        email="r@example.com", username="r", password="pw-12345-xyz"
    )
    assert root.role == User.Role.ADMIN and root.is_superuser
