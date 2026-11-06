from celery import shared_task


@shared_task(name="analysis.run_analysis")
def run_analysis(run_id: str) -> str:
    """Process one analysis run. The payload is only an ID; Postgres is the truth.

    A duplicate message, a cancelled run or a run another worker holds makes the claim
    fail, and the task returns without doing anything.
    """
    from modules.analysis import pipeline  # imported here: services imports this module

    return pipeline.process(run_id)
