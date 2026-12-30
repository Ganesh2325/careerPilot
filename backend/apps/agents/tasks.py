"""Celery entry points (queue ``agents``). Tasks receive ids only; state lives in Postgres."""

from __future__ import annotations

from celery import shared_task

from . import engine


@shared_task(acks_late=True, soft_time_limit=300, time_limit=330)
def run_agent_task(task_id: str) -> None:
    engine.execute_task(task_id)


@shared_task(acks_late=True)
def advance_workflow(workflow_id: str) -> None:
    engine.advance(workflow_id)


@shared_task
def sweep_agent_tasks() -> int:
    return engine.sweep()
