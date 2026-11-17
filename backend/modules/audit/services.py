import uuid

from modules.audit.models import AuditEvent
from shared.api.request_id import get_request_id


def record_event(
    *,
    actor=None,
    action,
    target_type,
    target_id="",
    before=None,
    after=None,
):
    request_id = get_request_id()
    return AuditEvent.objects.create(
        actor=actor,
        action=action,
        target_type=target_type,
        target_id=str(target_id),
        before=before,
        after=after,
        correlation_id=uuid.UUID(request_id) if request_id else None,
    )
