"""
models.py  -  Pydantic models = the shape of data crossing the API boundary.

These validate incoming JSON from the frontend and document what each endpoint
expects. Keeping them here (separate from the DB and the workflow) means the API
contract is easy to read in one place.
"""
from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field

# The five business actions the brief requires, plus the runtime capabilities.
# Listing them here gives us one source of truth for validation and the UI.
BUSINESS_ACTIONS = [
    "message_fulfillment_team",
    "message_payments_team",
    "message_logistics_team",
    "message_customer",
    "create_internal_note",
]


class SupervisorCreate(BaseModel):
    name: str
    base_instruction: str
    available_actions: list[str] = Field(default_factory=lambda: list(BUSINESS_ACTIONS))
    wakeup_aggressiveness: str = "balanced"      # low | balanced | high
    default_wakeup_seconds: int = 60
    model: Optional[str] = None                  # falls back to env AGENT_MODEL
    max_age_seconds: int = 86400


class RunCreate(BaseModel):
    supervisor_id: str
    order_id: str
    order_context: dict[str, Any] = Field(default_factory=dict)


class EventIn(BaseModel):
    # e.g. "shipment_delayed". Free-form so "unknown" events can be tested too.
    type: str
    data: dict[str, Any] = Field(default_factory=dict)


class InstructionIn(BaseModel):
    text: str
