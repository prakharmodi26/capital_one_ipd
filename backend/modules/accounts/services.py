from django.contrib.auth.password_validation import validate_password
from django.db import connection, transaction

from modules.accounts.models import User
from modules.audit.models import AuditEvent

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
        AuditEvent.objects.create(
            actor=None,
            action="user.bootstrap_admin",
            target_type="user",
            target_id=str(user.pk),
            after={"role": user.role, "status": user.status},
        )
        return user
