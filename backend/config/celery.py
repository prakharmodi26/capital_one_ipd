"""Celery application shared by the API (to enqueue) and the workers (to run).

Live and bulk analysis use one pipeline on two queues. Live work gets priority
by being served from its own queue, not by Redis message priorities.
"""

import os
from logging.config import dictConfig

from celery import Celery
from celery.signals import setup_logging
from kombu import Queue

LIVE_QUEUE = "live"
BULK_QUEUE = "bulk"

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

app = Celery("brand_photo")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.conf.task_queues = (Queue(LIVE_QUEUE), Queue(BULK_QUEUE))
app.autodiscover_tasks()


@setup_logging.connect
def use_the_project_logging(**kwargs):
    """Log from a worker the way the API does: one JSON object per line, with its extra fields.

    Without this Celery replaces the logging setup with its own plain-text format, which drops
    the fields (such as the model slots in use) that the project's log lines carry.
    """
    from django.conf import settings

    dictConfig(settings.LOGGING)
