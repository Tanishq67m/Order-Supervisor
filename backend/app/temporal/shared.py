"""
shared.py  -  Types/constants shared between the workflow and the FastAPI client.

IMPORTANT: this module must contain ONLY plain data (dataclasses, constants). The
workflow file imports it directly, and Temporal runs workflow code in a sandbox
that forbids non-deterministic imports (no DB, no network libs). Keeping this file
dependency-free is what lets both sides share it safely.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# The Temporal task queue name (worker and client must agree on this).
TASK_QUEUE = "order-supervisor"

# Signal + query names, referenced by both the workflow and the API. Constants
# avoid typos between "the thing that sends" and "the thing that receives".
SIG_EVENT = "submit_event"
SIG_INSTRUCTION = "add_instruction"
SIG_PAUSE = "pause"
SIG_RESUME = "resume"
SIG_TERMINATE = "terminate"
QUERY_STATE = "get_state"

# Events that end the order's life. When one of these is processed, the workflow
# does a final agent pass and then completes. (Workflow-owned completion rule.)
TERMINAL_EVENTS = {"delivered"}

# Good-to-have: after this many agent iterations, continue-as-new to keep the
# Temporal history small. Set high enough that normal demos don't trigger it.
CONTINUE_AS_NEW_AFTER = 50


@dataclass
class WorkflowParams:
    """Everything needed to start (or continue) an Order Supervisor workflow."""
    run_id: str                        # our DB run id (UUID as string)
    order_id: str
    base_instruction: str
    order_context: dict[str, Any]
    available_actions: list[str]
    wakeup_aggressiveness: str
    default_wakeup_seconds: int
    model: str
    max_age_seconds: int
    max_sleep_seconds: int

    # --- carried state, only used when continue_as_new hands off to a fresh run ---
    is_continuation: bool = False
    initial_memory: str = ""
    initial_guidance: str = ""
    initial_instructions: list[str] = field(default_factory=list)
    carried_events: list[dict] = field(default_factory=list)
