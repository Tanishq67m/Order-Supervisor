"""
workflows.py  -  THE long-running Order Supervisor workflow. This is the core of
the whole assignment, so it is heavily commented.

Mental model (from the brief): the workflow is like a person who mostly SLEEPS.
It wakes on three triggers, thinks, maybe acts, then goes back to sleep:
    1. workflow start        -> first look at the order
    2. an incoming signal    -> an event or a human instruction arrived
    3. a scheduled wake-up    -> the sleep timer expired, do a routine check

Crucially, the workflow only decides WHAT to do. It never touches the database or
calls Claude directly — all of that happens inside activities (see activities.py),
because Temporal requires workflow code to be deterministic and side-effect-free.

Completion is workflow-owned (NOT decided by the AI): the workflow finishes only
when a terminal event arrives, a human terminates it, or a max age is reached. The
agent may *recommend* closing, but that is advisory only.
"""
from __future__ import annotations

import asyncio
from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy

# Data-only imports are safe in the sandbox.
from app.temporal.shared import (
    CONTINUE_AS_NEW_AFTER,
    QUERY_STATE,
    SIG_EVENT,
    SIG_INSTRUCTION,
    SIG_PAUSE,
    SIG_RESUME,
    SIG_TERMINATE,
    TERMINAL_EVENTS,
    WorkflowParams,
)

# Activities (and the dataclasses they use) touch DB/network, so we import them
# through Temporal's pass-through so the sandbox doesn't try to reload them.
with workflow.unsafe.imports_passed_through():
    from app.temporal import activities as act
    from app.temporal.activities import (
        ClassifyRequest,
        FinalizeRequest,
        RunAgentRequest,
        SleepRequest,
        StatusRequest,
    )

# Standard options for quick DB activities vs. slower LLM activities.
_FAST = dict(
    start_to_close_timeout=timedelta(seconds=30),
    retry_policy=RetryPolicy(maximum_attempts=3),
)
_LLM = dict(
    start_to_close_timeout=timedelta(seconds=120),
    retry_policy=RetryPolicy(maximum_attempts=3),
)


@workflow.defn
class OrderSupervisorWorkflow:
    def __init__(self) -> None:
        # --- inbox filled by signals ---
        self._events: list[dict] = []           # queued incoming events
        self._instructions: list[str] = []       # all run-specific instructions
        self._unlogged_instructions: list[str] = []  # not yet written to timeline
        self._paused: bool = False
        self._terminate: bool = False
        # --- agent-owned state we keep in memory for fast queries ---
        self._memory: str = ""
        self._guidance: str = ""                 # wake-up guidance for the classifier
        self._sleep_seconds: int = 60
        # --- bookkeeping for the UI query ---
        self._status: str = "starting"
        self._sleep_state: str = "awake"
        self._next_wakeup: str = ""
        self._iterations: int = 0
        self._done: bool = False
        self._reason: str = ""

    # =====================================================================
    # MAIN LOOP
    # =====================================================================
    @workflow.run
    async def run(self, p: WorkflowParams) -> dict:
        self._load(p)

        if not p.is_continuation:
            # First-ever start of this order's supervisor.
            await workflow.execute_activity(act.init_run, p.run_id, **_FAST)
            await self._think("start", None, p)          # trigger #1: workflow start
        # (on a continuation we resume mid-life with carried memory/events)

        start = workflow.now()

        while not self._done:
            # ---- workflow-owned completion checks ----
            if (workflow.now() - start).total_seconds() >= p.max_age_seconds:
                self._reason = "max_age_reached"
                break
            if self._terminate:
                self._reason = "terminated_by_user"
                break

            # ---- paused? park here until resumed or terminated (no timers) ----
            if self._paused:
                self._status = self._sleep_state = "paused"
                await workflow.execute_activity(
                    act.set_status, StatusRequest(p.run_id, "paused", "paused"), **_FAST
                )
                await workflow.wait_condition(
                    lambda: (not self._paused) or self._terminate
                )
                if not self._terminate:  # resumed by the user
                    self._status = self._sleep_state = "awake"
                    await workflow.execute_activity(
                        act.set_status, StatusRequest(p.run_id, "awake", "awake"), **_FAST
                    )
                continue

            # ---- good-to-have: recycle history when it grows too long ----
            if self._iterations >= CONTINUE_AS_NEW_AFTER and not self._events:
                await self._continue_as_new(p)  # this does not return

            # ---- go to sleep until a signal arrives OR the timer fires ----
            await self._sleep(p)
            try:
                await workflow.wait_condition(
                    lambda: bool(self._events)
                    or bool(self._unlogged_instructions)
                    or self._paused
                    or self._terminate,
                    timeout=timedelta(seconds=self._sleep_seconds),
                )
            except asyncio.TimeoutError:
                # trigger #3: scheduled wake-up (nothing arrived; routine check)
                await self._wake()
                await self._think("scheduled", None, p)
                self._iterations += 1
                continue

            # We were woken early by a signal.
            if self._terminate or self._paused:
                continue  # let the top of the loop react

            await self._wake()  # trigger #2: signal arrived

            # 1) log + react to any newly added human instructions
            await self._drain_instructions(p)

            # 2) process every queued event through classifier -> maybe agent
            while self._events and not self._paused and not self._terminate:
                ev = self._events.pop(0)
                decision = await workflow.execute_activity(
                    act.handle_incoming_event,
                    ClassifyRequest(p.run_id, ev, p.wakeup_aggressiveness, self._guidance),
                    **_FAST,
                )
                if decision.wake:
                    await self._think("event", ev, p)
                    self._iterations += 1
                if ev.get("type") in TERMINAL_EVENTS:
                    self._reason = f"terminal_event:{ev.get('type')}"
                    self._done = True
                    break

        # ---- end of life: produce the final report (trigger for a final agent pass) ----
        report = await workflow.execute_activity(
            act.finalize,
            FinalizeRequest(
                run_id=p.run_id,
                base_instruction=p.base_instruction,
                order_context=p.order_context,
                memory=self._memory,
                model=p.model,
                reason=self._reason,
            ),
            **_LLM,
        )
        self._status = "completed"
        return {"reason": self._reason, "report": report}

    # =====================================================================
    # HELPERS
    # =====================================================================
    def _load(self, p: WorkflowParams) -> None:
        """Initialise state, restoring carried state on a continue_as_new."""
        self._sleep_seconds = p.default_wakeup_seconds
        if p.is_continuation:
            self._memory = p.initial_memory
            self._guidance = p.initial_guidance
            self._instructions = list(p.initial_instructions)
            self._events = list(p.carried_events)

    async def _think(self, trigger: str, event: dict | None, p: WorkflowParams) -> None:
        """Run the main agent, then execute whatever actions it chose."""
        decision = await workflow.execute_activity(
            act.run_agent,
            RunAgentRequest(
                run_id=p.run_id,
                trigger=trigger,
                base_instruction=p.base_instruction,
                order_context=p.order_context,
                available_actions=p.available_actions,
                wakeup_aggressiveness=p.wakeup_aggressiveness,
                max_sleep_seconds=p.max_sleep_seconds,
                model=p.model,
                memory=self._memory,
                latest_event=event,
                instructions=self._instructions,
            ),
            **_LLM,
        )
        # Adopt the agent's updated state.
        self._memory = decision.new_memory or self._memory
        self._guidance = decision.wakeup_guidance or self._guidance
        self._sleep_seconds = max(5, min(decision.sleep_seconds, p.max_sleep_seconds))

        # Execute each business action as its own activity (own retry + own record).
        for a in decision.actions:
            await workflow.execute_activity(
                act.execute_action, args=[p.run_id, {"name": a.name, "args": a.args}], **_FAST
            )

    async def _drain_instructions(self, p: WorkflowParams) -> None:
        if not self._unlogged_instructions:
            return
        pending = list(self._unlogged_instructions)
        self._unlogged_instructions.clear()
        for text in pending:
            await workflow.execute_activity(
                act.record_instruction, args=[p.run_id, text], **_FAST
            )
        # A human just steered the run, so give the agent a chance to react.
        await self._think("event", {"type": "instruction_update"}, p)
        self._iterations += 1

    async def _sleep(self, p: WorkflowParams) -> None:
        self._sleep_state = "sleeping"
        self._status = "sleeping"
        next_dt = workflow.now() + timedelta(seconds=self._sleep_seconds)
        self._next_wakeup = next_dt.isoformat()
        await workflow.execute_activity(
            act.go_to_sleep,
            SleepRequest(p.run_id, self._sleep_seconds, self._next_wakeup,
                         f"Sleeping ~{self._sleep_seconds}s until next check."),
            **_FAST,
        )

    async def _wake(self) -> None:
        self._sleep_state = "awake"
        self._status = "awake"

    async def _continue_as_new(self, p: WorkflowParams) -> None:
        """Hand off to a fresh workflow run with compacted, carried state."""
        new_params = WorkflowParams(
            run_id=p.run_id,
            order_id=p.order_id,
            base_instruction=p.base_instruction,
            order_context=p.order_context,
            available_actions=p.available_actions,
            wakeup_aggressiveness=p.wakeup_aggressiveness,
            default_wakeup_seconds=p.default_wakeup_seconds,
            model=p.model,
            max_age_seconds=p.max_age_seconds,
            max_sleep_seconds=p.max_sleep_seconds,
            is_continuation=True,
            initial_memory=self._memory,
            initial_guidance=self._guidance,
            initial_instructions=self._instructions,
            carried_events=self._events,
        )
        workflow.continue_as_new(new_params)

    # =====================================================================
    # SIGNALS  (how the outside world pokes a running workflow)
    # =====================================================================
    @workflow.signal(name=SIG_EVENT)
    async def submit_event(self, event: dict) -> None:
        self._events.append(event)

    @workflow.signal(name=SIG_INSTRUCTION)
    async def add_instruction(self, text: str) -> None:
        self._instructions.append(text)
        self._unlogged_instructions.append(text)

    @workflow.signal(name=SIG_PAUSE)
    async def pause(self) -> None:
        self._paused = True

    @workflow.signal(name=SIG_RESUME)
    async def resume(self) -> None:
        self._paused = False

    @workflow.signal(name=SIG_TERMINATE)
    async def terminate(self) -> None:
        self._terminate = True

    # =====================================================================
    # QUERY  (read-only live snapshot for the UI)
    # =====================================================================
    @workflow.query(name=QUERY_STATE)
    def get_state(self) -> dict:
        return {
            "status": self._status,
            "sleep_state": self._sleep_state,
            "next_wakeup_at": self._next_wakeup,
            "memory": self._memory,
            "wakeup_guidance": self._guidance,
            "instructions": self._instructions,
            "paused": self._paused,
            "iterations": self._iterations,
            "pending_events": len(self._events),
        }
