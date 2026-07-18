"""
main_agent.py  -  The "brain". Turns a situation (AgentInput) into a decision
(AgentDecision) by calling Claude.

Key idea for the whole project: this file knows NOTHING about Temporal. It just
takes data in and returns a decision. That is what makes the model swappable and
the architecture clean — you could replace Claude with any LLM (or the rule-based
fallback below) without touching workflow code.

Robustness: if there is no API key or the call fails, we fall back to a safe
rule-based decision so the system still runs end-to-end for a demo.
"""
from __future__ import annotations

import json
import re

from anthropic import AsyncAnthropic

from app.agent import prompts
from app.agent.types import AgentAction, AgentDecision, AgentInput
from app.config import settings

# Created lazily so importing this module never requires a key.
_client: AsyncAnthropic | None = None


def _get_client() -> AsyncAnthropic | None:
    global _client
    if not settings.anthropic_api_key:
        return None
    if _client is None:
        _client = AsyncAnthropic(api_key=settings.anthropic_api_key)
    return _client


def _extract_json(text: str) -> dict:
    """Parse the first JSON object out of a model reply, defensively."""
    text = text.strip()
    try:
        return json.loads(text)
    except Exception:
        pass
    # Fall back to grabbing the outermost {...} block.
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        return json.loads(match.group(0))
    raise ValueError(f"Could not parse JSON from model output: {text[:200]}")


async def _call_claude(system: str, user: str, model: str) -> dict:
    client = _get_client()
    if client is None:
        raise RuntimeError("no-api-key")
    # We prefill the assistant turn with "{" so the model is forced to continue a
    # JSON object rather than adding chit-chat. We then re-prepend the "{".
    resp = await client.messages.create(
        model=model,
        max_tokens=1024,
        system=system,
        messages=[
            {"role": "user", "content": user},
            {"role": "assistant", "content": "{"},
        ],
    )
    text = "{" + resp.content[0].text
    return _extract_json(text)


# ---------------------------------------------------------------------------
# Public API used by the Temporal activities.
# ---------------------------------------------------------------------------
async def run_decision(inp: AgentInput, model: str) -> AgentDecision:
    """One agent inference -> a structured decision."""
    try:
        data = await _call_claude(
            prompts.DECISION_SYSTEM,
            prompts.build_decision_user_prompt(inp),
            model,
        )
    except Exception as exc:  # no key, network error, bad JSON -> safe fallback
        return _fallback_decision(inp, str(exc))

    actions = [
        AgentAction(name=a.get("name", ""), args=a.get("args", {}))
        for a in data.get("actions", [])
        if a.get("name") in inp.available_actions
    ]
    sleep = int(data.get("sleep_seconds", 60) or 60)
    sleep = max(5, min(sleep, inp.max_sleep_seconds))
    return AgentDecision(
        reasoning=data.get("reasoning", ""),
        actions=actions,
        new_memory=data.get("new_memory", inp.memory),
        sleep_seconds=sleep,
        recommend_close=bool(data.get("recommend_close", False)),
        wakeup_guidance=data.get("wakeup_guidance", ""),
    )


async def run_final(inp: AgentInput, model: str) -> dict:
    """End-of-run report. Returns a dict with summary/actions/learnings/feedback."""
    try:
        return await _call_claude(
            prompts.FINAL_SYSTEM, prompts.build_final_user_prompt(inp), model
        )
    except Exception:
        return {
            "summary": inp.memory or "Order run completed.",
            "important_actions": [
                r.get("name") for r in inp.timeline_tail if r.get("kind") == "action"
            ],
            "learnings": ["(LLM unavailable — generated from timeline heuristically.)"],
            "feedback": ["Configure ANTHROPIC_API_KEY for a richer final report."],
        }


def _fallback_decision(inp: AgentInput, why: str) -> AgentDecision:
    """
    Deterministic backup so the demo never hard-fails. It reacts sensibly to the
    most important events and otherwise sleeps.
    """
    ev = (inp.latest_event or {}).get("type", "")
    actions: list[AgentAction] = []
    memory = inp.memory
    if ev == "payment_failed" and "message_payments_team" in inp.available_actions:
        actions = [AgentAction("message_payments_team", {"message": "Payment failed — please investigate."})]
        memory = "Payment failed; payments team notified. Watching for resolution."
    elif ev == "shipment_delayed" and "message_logistics_team" in inp.available_actions:
        actions = [AgentAction("message_logistics_team", {"message": "Shipment delayed — please expedite."})]
        memory = "Shipment delayed; logistics notified. Watching delivery."
    elif ev == "refund_requested" and "message_payments_team" in inp.available_actions:
        actions = [AgentAction("message_payments_team", {"message": "Customer requested a refund — please process."})]
    elif ev == "customer_message_received" and "message_customer" in inp.available_actions:
        actions = [AgentAction("message_customer", {"message": "Thanks for reaching out — we're on it."})]
    return AgentDecision(
        reasoning=f"[fallback: {why}] reacted to '{ev or inp.trigger}'.",
        actions=actions,
        new_memory=memory,
        sleep_seconds=min(60, inp.max_sleep_seconds),
        recommend_close=(ev == "delivered"),
    )
