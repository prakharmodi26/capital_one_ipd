"""Whether the vision model is answering, kept in Postgres so every process sees one state.

Workers report each try. After `MODEL_DOWN_FAILURE_THRESHOLD` outage-type failures in a row
(cannot connect, timeout, 5xx) the model counts as down. While it is down the scheduler
stops sending batch photos, so they wait without burning tries, and probes the model until
it answers. Live photos keep trying and fail with a clear error.
"""

import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import DateTimeField, ExpressionWrapper, Q
from django.db.models.functions import Now

from modules.analysis.models import ModelHealth

logger = logging.getLogger(__name__)


def _locked() -> ModelHealth:
    ModelHealth.objects.get_or_create(pk=1)
    return ModelHealth.objects.select_for_update().get(pk=1)


def is_down() -> bool:
    return ModelHealth.objects.filter(pk=1, is_down=True).exists()


def record_try(*, answered: bool, outage_failed: bool) -> None:
    """Fold one finished try into the state.

    Any answer from the model, even an unusable one, shows it is up and clears the count.
    A try that only met outage-type failures adds one. Other failures change nothing.
    """
    if not (answered or outage_failed):
        return
    with transaction.atomic():
        state = _locked()
        if answered:
            if state.is_down:
                logger.info("Model answered again; batch photos resume")
            state.consecutive_failures = 0
            state.is_down = False
            state.down_since = None
            state.save(update_fields=["consecutive_failures", "is_down", "down_since"])
            return
        state.consecutive_failures += 1
        fields = ["consecutive_failures"]
        if (
            state.consecutive_failures >= settings.MODEL_DOWN_FAILURE_THRESHOLD
            and not state.is_down
        ):
            state.is_down = True
            fields += ["is_down", "down_since", "last_probe_at"]
            state.down_since = state.last_probe_at = Now()
            logger.warning(
                "Model looks down; batch photos wait",
                extra={"failures": state.consecutive_failures},
            )
        state.save(update_fields=fields)


def claim_probe() -> bool:
    """True for exactly one caller per probe interval while the model is down."""
    interval = ExpressionWrapper(
        Now() - timedelta(seconds=settings.MODEL_PROBE_INTERVAL_SECONDS),
        output_field=DateTimeField(),
    )
    return bool(
        ModelHealth.objects.filter(pk=1, is_down=True)
        .filter(Q(last_probe_at__isnull=True) | Q(last_probe_at__lte=interval))
        .update(last_probe_at=Now())
    )


def mark_up() -> None:
    """The probe got an answer."""
    with transaction.atomic():
        state = _locked()
        if state.is_down:
            logger.info("Model answered the probe; batch photos resume")
        state.consecutive_failures = 0
        state.is_down = False
        state.down_since = None
        state.save(update_fields=["consecutive_failures", "is_down", "down_since"])
