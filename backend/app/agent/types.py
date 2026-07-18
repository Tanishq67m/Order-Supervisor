"""
types.py  -  The data structures passed between the workflow and the agent.

These are plain dataclasses on purpose. Temporal serialises them to JSON when it
moves data between the workflow and its activities, and dataclasses convert
cleanly. Think of these as the "contract" between the orchestration layer
(Temporal) and the thinking layer (the agent) — the whole reason the two stay
decoupled and the LLM is swappable.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Event:
    """Something that happened to the order. Events are just facts, no logic."""
    type: str                          # e.g. "shipment_delayed"
    data: dict[str, Any] = field(default_factory=dict)
    at: str = ""                       # ISO timestamp, set by the workflow


@dataclass
class AgentInput:
    """Everything the main agent needs to make ONE decision."""
    trigger: str                       # "start" | "event" | "scheduled" | "final"
    base_instruction: str              # the supervisor's standing mission
    order_context: dict[str, Any]      # customer, item, value, etc.
    memory: str                        # compact rolling memory
    timeline_tail: list[dict]          # last N timeline rows for recent context
    latest_event: dict | None          # the event that woke us, if any
    instructions: list[str]            # run-specific human instructions
    available_actions: list[str]       # which of the 5 actions are allowed
    wakeup_aggressiveness: str         # low | balanced | high
    max_sleep_seconds: int             # cap so demos stay watchable


@dataclass
class AgentAction:
    """A single business action the agent wants to execute."""
    name: str                          # one of the 5 business actions
    args: dict[str, Any] = field(default_factory=dict)


@dataclass
class AgentDecision:
    """The main agent's structured output for ONE inference."""
    reasoning: str                     # short human-readable "why"
    actions: list[AgentAction] = field(default_factory=list)
    new_memory: str = ""               # updated compact memory (rolling summary)
    sleep_seconds: int = 60            # how long to sleep before the next check
    recommend_close: bool = False      # agent SUGGESTS finishing (workflow decides)
    # Good-to-have: the agent teaches the classifier which future events matter.
    wakeup_guidance: str = ""


@dataclass
class ClassifierDecision:
    """The lightweight policy's verdict on an incoming event."""
    wake: bool                         # wake the expensive main agent now?
    importance: str                    # low | medium | high
    reason: str
