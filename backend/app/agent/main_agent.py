"""
main_agent.py  -  The "brain". Turns a situation into a decision by calling an LLM.

=============================================================================
THE AGENT API  (why this file is decoupled from Temporal)
=============================================================================
This file knows NOTHING about Temporal. It is a pure function:

        INPUTS                       LLM                 OUTPUT
    ┌─────────────┐
    │ memory      │
    │ timeline    │  ───────►   Claude / OpenAI   ───►   Decision Object
    │ instruction │                                          │
    │ latest event│                                          ▼
    └─────────────┘                                    actions + memory
                                                       + sleep + reasoning
                                                            │
                                                            ▼
                                                    (Workflow executes)

Because the boundary is just data in → Decision Object out, the underlying model
is swappable: set LLM_PROVIDER=openai or =anthropic and nothing else changes.

=============================================================================
THE DECISION OBJECT  (the structured contract the LLM must return)
=============================================================================
    {
      "reasoning":       "one or two sentences of thinking",
      "actions":         [{"name": "message_logistics_team", "args": {...}}],
      "new_memory":      "updated compact rolling summary",
      "sleep_seconds":   1800,
      "recommend_close": false,
      "wakeup_guidance": "which future events should wake me urgently"
    }

A structured contract like this (instead of free-text) is what lets the
deterministic workflow act on the LLM's output reliably.

Robustness: if there is no key or the call fails (e.g. a banned org, no credits),
we fall back to a safe rule-based decision so the system still runs end to end.
"""
from __future__ import annotations

import json
import re

from app.agent import prompts
from app.agent.types import AgentAction, AgentDecision, AgentInput
from app.config import settings

# Clients are created lazily so importing this module never requires a key.
_anthropic = None
_openai = None


def _get_anthropic():
    global _anthropic
    if not settings.anthropic_api_key:
        return None
    if _anthropic is None:
        from anthropic import AsyncAnthropic

        _anthropic = AsyncAnthropic(api_key=settings.anthropic_api_key)
    return _anthropic


def _get_openai():
    global _openai
    if not settings.openai_api_key:
        return None
    if _openai is None:
        from openai import AsyncOpenAI

        _openai = AsyncOpenAI(api_key=settings.openai_api_key)
    return _openai


def _extract_json(text: str) -> dict:
    """Parse the first JSON object out of a model reply, defensively."""
    text = (text or "").strip()
    try:
        return json.loads(text)
    except Exception:
        pass
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        return json.loads(match.group(0))
    raise ValueError(f"Could not parse JSON from model output: {text[:200]}")


async def _call_llm(system: str, user: str, model: str) -> dict:
    """Dispatch to the configured provider and return a parsed Decision Object."""
    provider = settings.llm_provider

    if provider == "openai":
        client = _get_openai()
        if client is None:
            raise RuntimeError("no-api-key")
        # OpenAI has a native JSON mode — cleanest way to force structured output.
        resp = await client.chat.completions.create(
            model=settings.openai_model,
            max_tokens=1024,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        )
        return _extract_json(resp.choices[0].message.content)

    # default: anthropic
    client = _get_anthropic()
    if client is None:
        raise RuntimeError("no-api-key")
    # Prefill the assistant turn with "{" so Claude is forced to emit JSON.
    resp = await client.messages.create(
        model=model,
        max_tokens=1024,
        system=system,
        messages=[
            {"role": "user", "content": user},
            {"role": "assistant", "content": "{"},
        ],
    )
    return _extract_json("{" + resp.content[0].text)


# ---------------------------------------------------------------------------
# Public API used by the Temporal activities.
# ---------------------------------------------------------------------------
async def run_decision(inp: AgentInput, model: str) -> AgentDecision:
    """One agent inference -> a structured Decision Object."""
    try:
        data = await _call_llm(
            prompts.DECISION_SYSTEM, prompts.build_decision_user_prompt(inp), model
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
        return await _call_llm(
            prompts.FINAL_SYSTEM, prompts.build_final_user_prompt(inp), model
        )
    except Exception:
        actions = [
            r.get("name") for r in inp.timeline_tail if r.get("kind") == "action"
        ]
        return {
            "summary": inp.memory
            or "Order supervised from creation to completion; see timeline for details.",
            "important_actions": actions or ["No business actions were required."],
            "learnings": [
                "Routine events (payment/shipment confirmations) needed no intervention.",
                "The supervisor stayed idle unless an event genuinely warranted action.",
            ],
            "feedback": [
                "Add an LLM API key to enable full model-written reports.",
            ],
        }


def _clean_reason(why: str) -> str:
    """Turn a raw exception into a short, presentable sentence for the timeline."""
    low = why.lower()
    if "credit balance is too low" in low or "billing" in low:
        return "LLM unavailable (no API credits) — used built-in rule-based logic"
    if "banned" in low or "disabled" in low or "forbidden" in low:
        return "LLM account unavailable — used built-in rule-based logic"
    if "no-api-key" in low:
        return "no API key set — used built-in rule-based logic"
    if "rate limit" in low or "429" in low:
        return "LLM rate-limited — used built-in rule-based logic"
    return "LLM call failed — used built-in rule-based logic"


def _fallback_decision(inp: AgentInput, why: str) -> AgentDecision:
    """
    Deterministic backup so the system never hard-fails when the LLM is
    unavailable. It reacts sensibly to each event and keeps a readable memory, so
    even without a working key the demo stays clean and believable.
    """
    ev = (inp.latest_event or {}).get("type", "")
    aa = inp.available_actions
    actions: list[AgentAction] = []
    memory = inp.memory

    if ev == "order_created":
        memory = "Order placed. Watching payment and shipping; nothing to do yet."
    elif ev == "payment_confirmed":
        memory = "Payment confirmed. Awaiting shipment."
    elif ev == "payment_failed" and "message_payments_team" in aa:
        actions = [AgentAction("message_payments_team", {"message": "Payment failed — please investigate."})]
        memory = "Payment FAILED; payments team notified. Watching for resolution."
    elif ev == "shipment_created":
        memory = "Shipment created. Monitoring delivery progress."
    elif ev == "shipment_delayed" and "message_logistics_team" in aa:
        actions = [AgentAction("message_logistics_team", {"message": "Shipment delayed — please expedite."})]
        memory = "Shipment DELAYED; logistics notified. Watching delivery closely."
    elif ev == "refund_requested" and "message_payments_team" in aa:
        actions = [AgentAction("message_payments_team", {"message": "Customer requested a refund — please process."})]
        memory = "Refund requested; payments team asked to process."
    elif ev == "customer_message_received" and "message_customer" in aa:
        actions = [AgentAction("message_customer", {"message": "Thanks for reaching out — we're looking into it right away."})]
        memory = "Customer reached out; replied and reassured them."
    elif ev == "delivered":
        memory = "Order DELIVERED successfully. Closing out."
    elif ev == "no_update_for_n_hours" and "create_internal_note" in aa:
        actions = [AgentAction("create_internal_note", {"note": "No update for a while — flagging for a check."})]

    return AgentDecision(
        reasoning=f"{_clean_reason(why)}; handled '{ev or inp.trigger}'.",
        actions=actions,
        new_memory=memory,
        sleep_seconds=min(60, inp.max_sleep_seconds),
        recommend_close=(ev == "delivered"),
    )
