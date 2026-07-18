"""
main.py  -  The FastAPI backend = the orchestration layer between the UI and
Temporal. It NEVER does AI reasoning itself; it just:
  * stores/reads supervisor templates and runs in Postgres,
  * starts a Temporal workflow per order,
  * forwards events / instructions / pause / resume / terminate as Temporal signals,
  * reads the live workflow snapshot via a Temporal query,
  * returns the timeline the UI displays.

Run it with:  uvicorn app.main:app --reload --port 8000
"""
from __future__ import annotations

import uuid

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app import db
from app.config import settings
from app.models import EventIn, InstructionIn, RunCreate, SupervisorCreate
from app.temporal.shared import (
    QUERY_STATE,
    SIG_EVENT,
    SIG_INSTRUCTION,
    SIG_PAUSE,
    SIG_RESUME,
    SIG_TERMINATE,
    TASK_QUEUE,
    WorkflowParams,
)
from app.temporal.workflows import OrderSupervisorWorkflow
from app.temporal_client import get_client

app = FastAPI(title="Order Supervisor API")

# The Next.js dev server runs on :3000 and calls this API from the browser.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def _startup() -> None:
    # Creates the pool AND applies schema.sql (safe to re-run).
    await db.get_pool()


@app.get("/api/health")
async def health() -> dict:
    return {"ok": True}


# ---------------------------------------------------------------------------
# Supervisors (templates)
# ---------------------------------------------------------------------------
@app.post("/api/supervisors")
async def create_supervisor(body: SupervisorCreate) -> dict:
    data = body.model_dump()
    if not data.get("model"):
        data["model"] = settings.agent_model
    return await db.create_supervisor(data)


@app.get("/api/supervisors")
async def list_supervisors() -> list[dict]:
    return await db.list_supervisors()


@app.get("/api/supervisors/{sup_id}")
async def get_supervisor(sup_id: str) -> dict:
    sup = await db.get_supervisor(sup_id)
    if not sup:
        raise HTTPException(404, "supervisor not found")
    return sup


# ---------------------------------------------------------------------------
# Runs  (each run == one supervised order == one Temporal workflow)
# ---------------------------------------------------------------------------
@app.post("/api/runs")
async def create_run(body: RunCreate) -> dict:
    sup = await db.get_supervisor(body.supervisor_id)
    if not sup:
        raise HTTPException(404, "supervisor not found")

    # A stable, human-readable workflow id. One workflow per order.
    workflow_id = f"order-{body.order_id}-{uuid.uuid4().hex[:8]}"

    run = await db.create_run(
        {
            "supervisor_id": body.supervisor_id,
            "order_id": body.order_id,
            "workflow_id": workflow_id,
            "order_context": body.order_context,
        }
    )

    params = WorkflowParams(
        run_id=run["id"],
        order_id=body.order_id,
        base_instruction=sup["base_instruction"],
        order_context=body.order_context,
        available_actions=sup["available_actions"],
        wakeup_aggressiveness=sup["wakeup_aggressiveness"],
        default_wakeup_seconds=sup["default_wakeup_seconds"],
        model=sup["model"],
        max_age_seconds=sup["max_age_seconds"],
        max_sleep_seconds=settings.max_sleep_seconds,
    )

    client = await get_client()
    await client.start_workflow(
        OrderSupervisorWorkflow.run,
        params,
        id=workflow_id,
        task_queue=TASK_QUEUE,
    )
    return run


@app.get("/api/runs")
async def list_runs() -> list[dict]:
    return await db.list_runs()


@app.get("/api/runs/{run_id}")
async def get_run(run_id: str) -> dict:
    run = await db.get_run(run_id)
    if not run:
        raise HTTPException(404, "run not found")
    run["timeline"] = await db.get_timeline(run_id)
    return run


@app.get("/api/runs/{run_id}/state")
async def get_run_state(run_id: str) -> dict:
    """Live snapshot straight from the running workflow (via a Temporal query)."""
    run = await db.get_run(run_id)
    if not run:
        raise HTTPException(404, "run not found")
    try:
        client = await get_client()
        handle = client.get_workflow_handle(run["workflow_id"])
        return await handle.query(QUERY_STATE)
    except Exception as exc:
        # Workflow may already be completed; fall back to the DB snapshot.
        return {"status": run["status"], "note": f"query unavailable: {exc}"}


# --- signal helpers -------------------------------------------------------
async def _signal(run_id: str, name: str, *args) -> None:
    run = await db.get_run(run_id)
    if not run:
        raise HTTPException(404, "run not found")
    client = await get_client()
    handle = client.get_workflow_handle(run["workflow_id"])
    await handle.signal(name, *args)


@app.post("/api/runs/{run_id}/events")
async def inject_event(run_id: str, body: EventIn) -> dict:
    await _signal(run_id, SIG_EVENT, {"type": body.type, "data": body.data})
    return {"ok": True, "delivered": body.type}


@app.post("/api/runs/{run_id}/instructions")
async def add_instruction(run_id: str, body: InstructionIn) -> dict:
    await _signal(run_id, SIG_INSTRUCTION, body.text)
    return {"ok": True}


@app.post("/api/runs/{run_id}/interrupt")
async def interrupt_run(run_id: str) -> dict:
    await _signal(run_id, SIG_PAUSE)
    return {"ok": True, "status": "paused"}


@app.post("/api/runs/{run_id}/resume")
async def resume_run(run_id: str) -> dict:
    await _signal(run_id, SIG_RESUME)
    return {"ok": True, "status": "resumed"}


@app.post("/api/runs/{run_id}/terminate")
async def terminate_run(run_id: str) -> dict:
    await _signal(run_id, SIG_TERMINATE)
    return {"ok": True, "status": "terminating"}
