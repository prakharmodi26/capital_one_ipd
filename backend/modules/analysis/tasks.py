from celery import shared_task

from modules.analysis.models import AnalysisRun


@shared_task(name="analysis.run_analysis")
def run_analysis(run_id: str) -> str:
    """Process one analysis run. The payload is only an ID; Postgres is the truth."""
    run = AnalysisRun.objects.get(pk=run_id)
    if run.status != AnalysisRun.Status.QUEUED:
        # Duplicate delivery, cancellation, or an already finished run.
        return run.status
    # Pipeline stages are added in later tasks.
    return run.status


@shared_task(name="analysis.reconcile_queued_runs")
def reconcile_queued_runs() -> int:
    """Periodic sweep that recovers queued runs whose queue message was lost."""
    from modules.analysis.services import requeue_stale_runs

    return requeue_stale_runs()
