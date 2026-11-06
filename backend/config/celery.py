"""Celery application shared by the API (to enqueue) and the workers (to run).

Live and bulk analysis use one pipeline on two queues. Live work gets priority
by being served from its own queue, not by Redis message priorities.
"""

import os

from celery import Celery
from kombu import Queue

LIVE_QUEUE = "live"
BULK_QUEUE = "bulk"

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

app = Celery("brand_photo")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.conf.task_queues = (Queue(LIVE_QUEUE), Queue(BULK_QUEUE))
app.autodiscover_tasks()
