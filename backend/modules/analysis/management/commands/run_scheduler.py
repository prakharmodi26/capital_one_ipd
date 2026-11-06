"""The scheduling process: sends due runs to the queues, recovers crashed workers' runs
and watches the model's health. See modules/analysis/scheduling.py.

Safe to run twice: rows are claimed with SKIP LOCKED and all times come from Postgres.
Live work still starts without it (the API sends new live runs itself); batches and
retries wait until it is running again.
"""

import logging
import signal
import threading

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import close_old_connections

from modules.analysis import scheduling

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Run the analysis scheduling process (one tick every ANALYSIS_SCHEDULER_TICK_SECONDS)."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Run a single tick and exit.")

    def handle(self, *args, **options):
        stop = threading.Event()
        for signum in (signal.SIGINT, signal.SIGTERM):
            signal.signal(signum, lambda *_: stop.set())
        logger.info(
            "Scheduler started", extra={"tick_seconds": settings.ANALYSIS_SCHEDULER_TICK_SECONDS}
        )
        while not stop.is_set():
            try:
                report = scheduling.run_tick()
            except Exception:
                logger.exception("Scheduler tick failed")
            else:
                if report["sent"] or any(report["recovered"].values()) or report["probe"]:
                    logger.info("Scheduler tick", extra=report)
            if options["once"]:
                break
            stop.wait(settings.ANALYSIS_SCHEDULER_TICK_SECONDS)
            close_old_connections()  # a database restart must not wedge the loop
        logger.info("Scheduler stopped")
