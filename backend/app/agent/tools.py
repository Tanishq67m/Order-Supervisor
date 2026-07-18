"""
tools.py  -  The catalogue of business ACTIONS the agent can take.

The brief requires exactly these 5 actions. They are "mocked": executing one does
NOT call any real email/Slack API. Instead it produces a small result record that
the workflow stores in the activity_log (see activities.execute_action). That is
enough to satisfy the requirement "each action creates an activity record".

We keep a human-readable description for each action so the agent's prompt can
explain when to use it. Adding a new action later = one entry here + allow it in a
supervisor's available_actions. That is the "extensibility" the brief asks for.
"""
from __future__ import annotations

from typing import Any

# name -> (short label, guidance shown to the agent, which args are expected)
ACTION_CATALOG: dict[str, dict[str, Any]] = {
    "message_fulfillment_team": {
        "label": "Message fulfillment team",
        "when": "Warehouse/packing problems, stock issues, or fulfillment delays.",
        "args": ["message"],
    },
    "message_payments_team": {
        "label": "Message payments team",
        "when": "Payment failures, refunds, chargebacks, or billing questions.",
        "args": ["message"],
    },
    "message_logistics_team": {
        "label": "Message logistics team",
        "when": "Shipping/carrier issues, shipment delays, or delivery exceptions.",
        "args": ["message"],
    },
    "message_customer": {
        "label": "Message customer",
        "when": "Proactively update or reassure the customer. Be empathetic.",
        "args": ["message"],
    },
    "create_internal_note": {
        "label": "Create internal note",
        "when": "Record an observation or decision for the audit trail. Not sent to anyone.",
        "args": ["note"],
    },
}


def action_descriptions(allowed: list[str]) -> str:
    """Render the allowed actions as a bullet list for the agent's prompt."""
    lines = []
    for name in allowed:
        meta = ACTION_CATALOG.get(name)
        if not meta:
            continue
        args = ", ".join(meta["args"])
        lines.append(f'- {name}(args: {args}) — {meta["when"]}')
    return "\n".join(lines)


def simulate_action(name: str, args: dict[str, Any]) -> dict[str, Any]:
    """
    "Execute" a mocked action. Returns a result record. In a real system this is
    where you'd call Slack/email/etc. Here we just echo a believable result so the
    demo shows the action happening and it gets stored as an activity.
    """
    meta = ACTION_CATALOG.get(name)
    if not meta:
        return {"ok": False, "error": f"unknown action '{name}'"}
    return {
        "ok": True,
        "action": name,
        "label": meta["label"],
        "args": args,
        "result": f'[mock] {meta["label"]} executed successfully.',
    }
