"""
classifier.py  -  The lightweight "should I even wake the expensive agent?" policy.

Why this exists: waking the main Claude agent costs money and time. Most events
(payment_confirmed, shipment_created) are routine and need no thought. So every
incoming event first passes through this cheap gatekeeper. Only if it decides the
event is important does the workflow run the full agent. Otherwise it logs the
event and goes back to sleep until the next scheduled wake-up.

This is deliberately RULE-BASED (no LLM call) so it is instant, free, and
predictable — exactly what the brief means by "a simple implementation is
acceptable". Two nice extras are included:
  * unknown-event escalation (good-to-have): an event type we don't recognise is
    treated as important, so we never silently ignore something new.
  * agent-generated wake-up guidance (good-to-have): the main agent can leave a
    note like "treat customer_message_received as urgent for this order", and the
    classifier will honour it.
"""
from __future__ import annotations

from app.agent.types import ClassifierDecision

# Baseline importance of each known event type.
_IMPORTANCE: dict[str, str] = {
    "order_created": "medium",
    "payment_confirmed": "low",
    "payment_failed": "high",
    "shipment_created": "low",
    "shipment_delayed": "high",
    "delivered": "high",              # terminal — always worth a final look
    "refund_requested": "high",
    "customer_message_received": "high",
    "no_update_for_n_hours": "medium",
}

_RANK = {"low": 1, "medium": 2, "high": 3}

# How eager each aggressiveness level is. Lower threshold = wakes more easily.
#   high      -> wake on ANYTHING (rank >= 1)
#   balanced  -> wake on medium or high (rank >= 2)
#   low       -> wake only on high (rank >= 3)
_THRESHOLD = {"high": 1, "balanced": 2, "low": 3}


def classify(
    event_type: str,
    aggressiveness: str = "balanced",
    wakeup_guidance: str = "",
) -> ClassifierDecision:
    """Decide whether an event is important enough to wake the main agent."""
    guidance = (wakeup_guidance or "").lower()

    # 1) Unknown event -> escalate. We never ignore something we don't understand.
    if event_type not in _IMPORTANCE:
        return ClassifierDecision(
            wake=True,
            importance="high",
            reason=f"Unknown event '{event_type}' — escalating to the agent to be safe.",
        )

    importance = _IMPORTANCE[event_type]

    # 2) Honour agent-generated guidance. If the agent flagged this event type as
    #    something to watch for this order, wake regardless of the baseline.
    if event_type in guidance:
        return ClassifierDecision(
            wake=True,
            importance="high",
            reason=f"Event matches agent wake-up guidance for this run.",
        )

    # 3) Baseline rule: compare the event's importance to the aggressiveness threshold.
    threshold = _THRESHOLD.get(aggressiveness, 2)
    wake = _RANK[importance] >= threshold
    reason = (
        f"'{event_type}' is {importance} importance; "
        f"aggressiveness='{aggressiveness}' -> "
        + ("wake the agent now." if wake else "stay asleep until the next check.")
    )
    return ClassifierDecision(wake=wake, importance=importance, reason=reason)
