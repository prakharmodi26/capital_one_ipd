"""Admin account management: create users, change role or status, reset passwords.

Views stay thin and call these functions, so the rules live in one place.
"""

from django.contrib.auth import SESSION_KEY, login, update_session_auth_hash
from django.contrib.auth.hashers import make_password
from django.contrib.auth.password_validation import validate_password
from django.contrib.sessions.models import Session
from django.db import connection, transaction
from django.utils import timezone

from modules.accounts.models import AccessRequest, User
from modules.audit.services import record_event
from shared.api.exceptions import Conflict

_DJANGO_USER_KEY = "_auth_user_id"


def sign_in(request, user):
    """Log the user in on a brand new session id, every time.

    Django's login() keeps the id when the same user signs in again on a session that
    is already signed in, so rotate it explicitly before logging in.
    """
    if SESSION_KEY in request.session:  # not request.user: DRF resets it to anonymous
        request.session.cycle_key()
    login(request, user)


@transaction.atomic
def create_user(*, email, username, password, role, actor=None):
    user = User.objects.create_user(email=email, username=username, password=password, role=role)
    record_event(
        actor=actor,
        action="user.created",
        target_type="user",
        target_id=user.pk,
        after={"role": user.role, "status": user.status},
    )
    return user


def update_profile(user, *, name=None, team=None, preferences=None):
    """Change the profile fields a person may edit on themselves. None means leave as is."""
    fields = []
    for field, value in (("name", name), ("team", team), ("preferences", preferences)):
        if value is not None:
            setattr(user, field, value)
            fields.append(field)
    if fields:
        user.save(update_fields=fields)
    return user


@transaction.atomic
def update_user(user_id, *, role=None, status=None, actor=None):
    """Change a user's role and/or status. Deactivating ends all their sessions."""
    user = User.objects.select_for_update().get(pk=user_id)
    before = {"role": user.role, "status": user.status}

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
    after = {"role": user.role, "status": user.status}
    if after != before:
        record_event(
            actor=actor,
            action="user.updated",
            target_type="user",
            target_id=user.pk,
            before=before,
            after=after,
        )
    return user


@transaction.atomic
def reset_password(user_id, *, password, actor=None):
    """Set a new password chosen by the admin and sign the user out everywhere."""
    user = User.objects.select_for_update().get(pk=user_id)
    user.set_password(password)
    user.save(update_fields=["password"])
    end_sessions(user)
    record_event(
        actor=actor,
        action="user.password_reset",
        target_type="user",
        target_id=user.pk,
        after={"sessions_revoked": True},
    )
    return user


@transaction.atomic
def change_password(request, *, new_password):
    """Set the signed-in person's new password.

    Their other sessions are signed out. This one stays signed in on a new session id.
    """
    user = User.objects.select_for_update().get(pk=request.user.pk)
    user.set_password(new_password)
    user.save(update_fields=["password"])
    end_sessions(user)
    update_session_auth_hash(request, user)  # new session id, tied to the new password
    return user


def end_sessions(user):
    """Delete every stored session that belongs to this user."""
    stale = [
        s.pk
        for s in Session.objects.filter(expire_date__gt=timezone.now())
        if s.get_decoded().get(_DJANGO_USER_KEY) == str(user.pk)
    ]
    Session.objects.filter(pk__in=stale).delete()


def _active_admin_count(*, exclude):
    return (
        User.objects.filter(role=User.Role.ADMIN, status=User.Status.ACTIVE)
        .exclude(pk=exclude.pk)
        .count()
    )


def submit_access_request(*, email, username, password, reason):
    """Save a request. The password is hashed right away so nobody can read it."""
    return AccessRequest.objects.create(
        email=email.lower(),
        username=username,
        password_hash=make_password(password),
        reason=reason,
    )


@transaction.atomic
def approve_access_request(request_id, *, admin):
    """Create the account with the password the person chose, then close the request."""
    access = _lock_pending(request_id)
    taken = (
        User.objects.filter(email__iexact=access.email).exists()
        or User.objects.filter(username=access.username).exists()
    )
    if taken:
        raise Conflict("ACCOUNT_EXISTS", "A user with this email or username already exists.")

    user = User(email=access.email, username=access.username, role=User.Role.USER)
    user.password = access.password_hash  # already hashed, so we copy it as is
    user.save()

    _decide(access, AccessRequest.Status.APPROVED, admin)
    record_event(
        actor=admin,
        action="user.created",
        target_type="user",
        target_id=user.pk,
        after={"role": user.role, "status": user.status, "source": "approved_request"},
    )
    return user


@transaction.atomic
def reject_access_request(request_id, *, admin):
    access = _lock_pending(request_id)
    _decide(access, AccessRequest.Status.REJECTED, admin)
    return access


def _lock_pending(request_id):
    """Load the request and lock it, so two admins can't decide it at the same time."""
    access = AccessRequest.objects.select_for_update().get(pk=request_id)
    if access.status != AccessRequest.Status.PENDING:
        raise Conflict("REQUEST_DECIDED", "This request was already approved or rejected.")
    return access


def _decide(access, status, admin):
    access.status = status
    access.decided_at = timezone.now()
    access.decided_by = admin
    access.password_hash = ""  # we don't need it anymore, so don't keep it around
    access.save(update_fields=["status", "decided_at", "decided_by", "password_hash"])
    record_event(
        actor=admin,
        action=f"access_request.{status}",
        target_type="access_request",
        target_id=access.pk,
        after={"status": status},
    )


# Serializes concurrent bootstrap runs so two of them cannot both create an admin.
_BOOTSTRAP_LOCK_KEY = 726_001


def bootstrap_first_admin(*, email, username, password):
    """Create the first admin. Returns the user, or None if an admin already exists."""
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [_BOOTSTRAP_LOCK_KEY])
        if User.objects.filter(role=User.Role.ADMIN).exists():
            return None
        validate_password(password, user=User(email=email, username=username))
        user = User.objects.create_user(
            email=email, username=username, password=password, role=User.Role.ADMIN
        )
        # No actor: the account is created by the deployment, not by a signed-in user.
        record_event(
            actor=None,
            action="user.bootstrap_admin",
            target_type="user",
            target_id=str(user.pk),
            after={"role": user.role, "status": user.status},
        )
        return user
