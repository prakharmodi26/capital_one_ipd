"""Admin account management: create users, change role or status, reset passwords.

Views stay thin and call these functions, so the rules live in one place.
"""

from django.contrib.sessions.models import Session
from django.db import transaction
from django.utils import timezone

from modules.accounts.models import User
from shared.api.exceptions import Conflict

# Keys a session can use to point at its user: Django's real login (3.2) and
# the Sprint 1 stub login, which stores the email.
_DJANGO_USER_KEY = "_auth_user_id"
_STUB_EMAIL_KEY = "stub_email"


def create_user(*, email, username, password, role):
    return User.objects.create_user(email=email, username=username, password=password, role=role)


@transaction.atomic
def update_user(user_id, *, role=None, status=None):
    """Change a user's role and/or status. Deactivating ends all their sessions."""
    user = User.objects.select_for_update().get(pk=user_id)

    removes_admin = (
        user.role == User.Role.ADMIN
        and user.is_active
        and (role == User.Role.USER or status == User.Status.DEACTIVATED)
    )
    if removes_admin and _active_admin_count(exclude=user) == 0:
        raise Conflict("LAST_ADMIN", "The last active admin cannot be demoted or deactivated.")

    if role is not None:
        user.role = role
    if status == User.Status.DEACTIVATED and user.is_active:
        user.status = User.Status.DEACTIVATED
        user.deactivated_at = timezone.now()
        end_sessions(user)
    elif status == User.Status.ACTIVE and not user.is_active:
        user.status = User.Status.ACTIVE
        user.deactivated_at = None

    user.save(update_fields=["role", "status", "deactivated_at"])
    return user


@transaction.atomic
def reset_password(user_id, *, password):
    """Set a new password chosen by the admin and sign the user out everywhere."""
    user = User.objects.select_for_update().get(pk=user_id)
    user.set_password(password)
    user.save(update_fields=["password"])
    end_sessions(user)
    return user


def end_sessions(user):
    """Delete every stored session that belongs to this user."""
    targets = {_DJANGO_USER_KEY: str(user.pk), _STUB_EMAIL_KEY: user.email}
    stale = [
        s.pk
        for s in Session.objects.filter(expire_date__gt=timezone.now())
        if any(s.get_decoded().get(key) == value for key, value in targets.items())
    ]
    Session.objects.filter(pk__in=stale).delete()


def _active_admin_count(*, exclude):
    return (
        User.objects.filter(role=User.Role.ADMIN, status=User.Status.ACTIVE)
        .exclude(pk=exclude.pk)
        .count()
    )
