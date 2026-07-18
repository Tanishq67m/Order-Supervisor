"""
prompts.py  -  The text we send to Claude. Kept separate so prompt tweaks never
touch orchestration code.

Two prompts:
  * DECISION  -> the per-inference prompt. Claude sees memory + recent timeline +
                 the triggering event, and returns a JSON decision (actions,
                 updated memory, how long to sleep, whether to recommend closing,
                 and optional wake-up guidance).
  * FINAL     -> the end-of-run prompt. Claude writes the final summary, key
                 actions, learnings, and feedback.
"""
from __future__ import annotations

import json

from app.agent.tools import action_descriptions
from app.agent.types import AgentInput

DECISION_SYSTEM = """You are an autonomous Order Supervisor: a long-running AI \
agent that watches ONE e-commerce order from creation to completion.

You are woken up occasionally — at the start, when an important event arrives, or \
on a scheduled check. You are NOT running in a loop; after each decision you go \
back to sleep. So each time you wake, decide what (if anything) to do, then choose \
how long to sleep before the next check.

Principles:
- Do nothing when nothing is wrong. It is completely fine to take zero actions and \
just go back to sleep. Do not spam teams or the customer.
- Act decisively on real problems (payment failures, delays, refunds, unhappy \
customers). Contact the RIGHT team for the problem.
- Keep a compact memory: a few sentences capturing the order's current situation, \
open concerns, and what you're waiting for. Rewrite it each time so it stays short.
- You may RECOMMEND closing the run when the order looks truly finished, but the \
workflow itself owns completion — your recommendation is only advisory.

You MUST reply with ONLY a JSON object (no prose, no markdown) of this exact shape:
{
  "reasoning": "one or two sentences on your thinking",
  "actions": [{"name": "<action_name>", "args": {"message": "..."}}],
  "new_memory": "the updated compact memory (<= 5 sentences)",
  "sleep_seconds": <integer seconds to sleep before next check>,
  "recommend_close": <true|false>,
  "wakeup_guidance": "optional: which future event types should wake you urgently"
}
If you have nothing to do, return an empty actions list."""

FINAL_SYSTEM = """You are the Order Supervisor writing your END-OF-RUN report now \
that this order's workflow is finishing. Reflect on the whole run.

Reply with ONLY a JSON object of this exact shape:
{
  "summary": "a short paragraph summarising what happened to this order",
  "important_actions": ["bullet strings of the key actions you took"],
  "learnings": ["bullet strings: what patterns or lessons emerged"],
  "feedback": ["bullet strings: recommendations to improve future handling"]
}"""


def build_decision_user_prompt(inp: AgentInput) -> str:
    """Assemble the situation report the agent reasons over."""
    parts: list[str] = []
    parts.append(f"TRIGGER: {inp.trigger}  (why you were woken)")
    parts.append(f"\nBASE INSTRUCTION (your standing mission):\n{inp.base_instruction}")
    parts.append(f"\nORDER CONTEXT:\n{json.dumps(inp.order_context, indent=2)}")

    if inp.instructions:
        joined = "\n".join(f"- {i}" for i in inp.instructions)
        parts.append(f"\nRUN-SPECIFIC INSTRUCTIONS (added by a human, obey these):\n{joined}")

    parts.append(f"\nCURRENT MEMORY (your compact summary so far):\n{inp.memory or '(empty — this is the start)'}")

    if inp.timeline_tail:
        rows = "\n".join(
            f"- [{r.get('kind')}] {r.get('name')}: {r.get('summary')}"
            for r in inp.timeline_tail
        )
        parts.append(f"\nRECENT TIMELINE (most recent last):\n{rows}")

    if inp.latest_event:
        parts.append(f"\nTRIGGERING EVENT:\n{json.dumps(inp.latest_event, indent=2)}")

    parts.append(f"\nACTIONS AVAILABLE TO YOU:\n{action_descriptions(inp.available_actions)}")
    parts.append(
        f"\nSLEEP GUIDANCE: choose sleep_seconds between 5 and {inp.max_sleep_seconds}. "
        "Sleep short if you're actively watching a problem, longer if things are calm."
    )
    return "\n".join(parts)


def build_final_user_prompt(inp: AgentInput) -> str:
    parts = [
        f"BASE INSTRUCTION:\n{inp.base_instruction}",
        f"\nORDER CONTEXT:\n{json.dumps(inp.order_context, indent=2)}",
        f"\nFINAL MEMORY:\n{inp.memory}",
    ]
    if inp.timeline_tail:
        rows = "\n".join(
            f"- [{r.get('kind')}] {r.get('name')}: {r.get('summary')}"
            for r in inp.timeline_tail
        )
        parts.append(f"\nFULL TIMELINE (chronological):\n{rows}")
    return "\n".join(parts)
