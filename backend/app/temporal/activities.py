"""
activities.py  -  The workflow's "hands". Everything with a side effect lives here.

Temporal rule you must remember: the WORKFLOW code must be deterministic and can't
do I/O (no database, no HTTP, no LLM calls). Any of that has to happen inside an
ACTIVITY. So the workflow decides WHAT to do, and these activities actually DO it:
talk to Postgres, run the classifier, call Claude, "execute" business actions.

Activities are automatically retried by Temporal if they fail, which is why all
our fragile work (DB writes, network calls) is safely down here.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from temporalio import activity

from app import db
from app.agent import main_agent
from app.agent.classifier import classify
from app.agent.tools import simulate_action
from app.agent.types import AgentDecision, AgentInput, ClassifierDecision


# --- activity input containers (single-arg dataclasses keep call sites tidy) ---
@dataclass
class RunAgentRequest:
    run_id: str
    trigger: str
    base_instruction: str
    order_context: dict[str, Any]
    available_actions: list[str]
    wakeup_aggressiveness: str
    max_sleep_seconds: int
    model: str
    memory: str = ""
    latest_event: dict | None = None
    instructions: list[str] = field(default_factory=list)


@dataclass
class ClassifyRequest:
    run_id: str
    event: dict
    wakeup_aggressiveness: str
    wakeup_guidance: str


@dataclass
class SleepRequest:
    run_id: str
    sleep_seconds: int
    next_wakeup_at: str  # ISO string from the workflow
    reason: str = ""


@dataclass
class StatusRequest:
    run_id: str
    status: str
    sleep_state: str


@dataclass
class FinalizeRequest:
    run_id: str
    base_instruction: str
    order_context: dict[str, Any]
    memory: str
    model: str
    reason: str


def _tail(rows: list[dict], n: int = 12) -> list[dict]:
    """Keep the timeline we hand the LLM small (simple context compaction)."""
    slim = [
        {"kind": r["kind"], "name": r["name"], "summary": r["summary"]}
        for r in rows
    ]
    return slim[-n:]


@activity.defn
async def init_run(run_id: str) -> None:
    """Mark the run live and drop a first breadcrumb on the timeline."""
    await db.update_run_state(run_id, status="awake", sleep_state="awake")
    await db.log_activity(run_id, "system", "workflow_started",
                          "Supervisor workflow started for this order.")


@activity.defn
async def handle_incoming_event(req: ClassifyRequest) -> ClassifierDecision:
    """
    Log an incoming event, then run the cheap classifier to decide whether it is
    worth waking the main agent. Both the event and the decision go on the timeline.
    """
    etype = req.event.get("type", "unknown")
    await db.log_activity(req.run_id, "event", etype,
                          f"Event received: {etype}", req.event)
    decision = classify(etype, req.wakeup_aggressiveness, req.wakeup_guidance)
    await db.log_activity(
        req.run_id, "wakeup_decision",
        "wake" if decision.wake else "stay_asleep",
        decision.reason,
        {"importance": decision.importance, "wake": decision.wake},
    )
    return decision


@activity.defn
async def run_agent(req: RunAgentRequest) -> AgentDecision:
    """
    Fetch recent context, ask Claude for a decision, and persist the outcome
    (reasoning, updated memory, wake-up guidance). Actions are RETURNED but
    executed by a separate activity so each is its own retriable record.
    """
    timeline = await db.get_timeline(req.run_id)
    agent_input = AgentInput(
        trigger=req.trigger,
        base_instruction=req.base_instruction,
        order_context=req.order_context,
        memory=req.memory,
        timeline_tail=_tail(timeline),
        latest_event=req.latest_event,
        instructions=req.instructions,
        available_actions=req.available_actions,
        wakeup_aggressiveness=req.wakeup_aggressiveness,
        max_sleep_seconds=req.max_sleep_seconds,
    )
    decision = await main_agent.run_decision(agent_input, req.model)

    await db.log_activity(
        req.run_id, "reasoning", f"agent_{req.trigger}",
        decision.reasoning or "(no reasoning)",
        {"sleep_seconds": decision.sleep_seconds,
         "recommend_close": decision.recommend_close,
         "num_actions": len(decision.actions)},
    )
    # Persist the rolling memory and any new wake-up guidance for the classifier.
    await db.update_run_state(
        req.run_id,
        memory_summary=decision.new_memory or req.memory,
        wakeup_guidance=decision.wakeup_guidance or "",
    )
    return decision


@activity.defn
async def execute_action(run_id: str, action: dict) -> dict:
    """'Execute' one mocked business action and store it as an activity record."""
    name = action.get("name", "")
    args = action.get("args", {})
    result = simulate_action(name, args)
    summary = args.get("message") or args.get("note") or result.get("result", name)
    await db.log_activity(run_id, "action", name, str(summary),
                          {"args": args, "result": result})
    return result


@activity.defn
async def go_to_sleep(req: SleepRequest) -> None:
    """Record that the workflow is sleeping until next_wakeup_at."""
    dt = datetime.fromisoformat(req.next_wakeup_at)
    await db.update_run_state(req.run_id, status="sleeping",
                             sleep_state="sleeping", next_wakeup_at=dt)
    await db.log_activity(
        req.run_id, "sleep", "sleep",
        req.reason or f"Sleeping ~{req.sleep_seconds}s until next check.",
        {"sleep_seconds": req.sleep_seconds, "next_wakeup_at": req.next_wakeup_at},
    )


@activity.defn
async def set_status(req: StatusRequest) -> None:
    """Update run status (awake/paused/terminated) and log it."""
    await db.update_run_state(req.run_id, status=req.status, sleep_state=req.sleep_state)
    await db.log_activity(req.run_id, "status", req.status,
                          f"Run status changed to {req.status}.")


@activity.defn
async def record_instruction(run_id: str, text: str) -> None:
    await db.log_activity(run_id, "instruction", "instruction_added", text)


@activity.defn
async def finalize(req: FinalizeRequest) -> dict:
    """Produce and store the end-of-run report (summary/actions/learnings/feedback)."""
    timeline = await db.get_timeline(req.run_id)
    agent_input = AgentInput(
        trigger="final",
        base_instruction=req.base_instruction,
        order_context=req.order_context,
        memory=req.memory,
        timeline_tail=_tail(timeline, n=40),
        latest_event=None,
        instructions=[],
        available_actions=[],
        wakeup_aggressiveness="balanced",
        max_sleep_seconds=0,
    )
    report = await main_agent.run_final(agent_input, req.model)
    report["_completion_reason"] = req.reason
    # A user-terminated run reads as "terminated"; natural endings read "completed".
    final_status = "terminated" if req.reason.startswith("terminated") else "completed"
    await db.update_run_state(req.run_id, status=final_status,
                             sleep_state="done", final_output=report)
    await db.log_activity(req.run_id, "final", "final_report",
                          report.get("summary", "Run completed."), report)
    return report
