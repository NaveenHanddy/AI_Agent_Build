from celery import shared_task


@shared_task(name="workflows.advance")
def advance_workflow(run_id: int) -> None:
    """Move a workflow run on (workflows.services.advance). Queued after commit whenever a run
    starts or resumes, an agent step finishes, or a gate is decided."""
    from workflows.services import advance

    advance(run_id)
