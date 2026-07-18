"""
worker.py  -  The Temporal WORKER process.

Temporal itself (the server) only stores workflow state and schedules work. It
does NOT run your Python. THIS process is what actually executes the workflow code
and the activities. You run it in its own terminal:

    python -m app.temporal.worker

If you don't run the worker, workflows will start but never make progress (they'll
just sit in the queue). Keep this running during the whole demo.
"""
from __future__ import annotations

import asyncio
import logging

from temporalio.client import Client
from temporalio.worker import Worker

from app.config import settings
from app.db import get_pool
from app.temporal import activities as act
from app.temporal.shared import TASK_QUEUE
from app.temporal.workflows import OrderSupervisorWorkflow

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("worker")


async def main() -> None:
    # Warm up the DB pool once so the first activity isn't slow.
    await get_pool()

    client = await Client.connect(
        settings.temporal_host, namespace=settings.temporal_namespace
    )
    log.info("Connected to Temporal at %s", settings.temporal_host)

    worker = Worker(
        client,
        task_queue=TASK_QUEUE,
        workflows=[OrderSupervisorWorkflow],
        activities=[
            act.init_run,
            act.handle_incoming_event,
            act.run_agent,
            act.execute_action,
            act.go_to_sleep,
            act.set_status,
            act.record_instruction,
            act.finalize,
        ],
    )
    log.info("Worker started on task queue '%s'. Waiting for work...", TASK_QUEUE)
    await worker.run()


if __name__ == "__main__":
    asyncio.run(main())
