# Architecture Note

## Big picture

```
   Browser (Next.js UI, :3000)
        │  REST
        ▼
   FastAPI backend (:8000) ──────────► PostgreSQL (:5432)
        │  Temporal client              (supervisors, runs, activity_log)
        │  start / signal / query
        ▼
   Temporal server (:7233) ── schedules ──► Worker process
                                              │  runs workflow + activities
                                              ▼
                          OrderSupervisorWorkflow (one per order)
                                              │  executes activities
                                              ▼
                          Activities ──► Postgres  +  Claude (agent brain)
```

Two ideas drive the whole design:

1. **One long-running Temporal workflow per order.** It is born when the order is
   created and lives until the order reaches a terminal state (or is terminated).
   It is not a request/response handler — it mostly *sleeps*.
2. **A hard split between orchestration and thinking.** Temporal orchestrates
   (waits, wakes, retries, remembers). The agent thinks (decides actions). They
   talk only through small dataclasses, so the LLM is swappable and the workflow
   logic never changes when you change models.

## Components

| Layer | Files | Responsibility |
| --- | --- | --- |
| UI | `frontend/app/*` | Create templates, start runs, inject events, add instructions, pause/resume/terminate, watch timeline + memory + final report. |
| API | `backend/app/main.py` | Thin orchestration layer. Stores data, starts workflows, forwards signals, exposes a live query. **Never** calls the LLM. |
| Persistence | `backend/app/db.py`, `schema.sql` | `supervisors`, `runs`, and a single `activity_log` timeline table. |
| Workflow | `backend/app/temporal/workflows.py` | The long-running brain-stem: sleep/wake loop, signal handlers, completion rules, `continue_as_new`. Deterministic, no I/O. |
| Activities | `backend/app/temporal/activities.py` | All side effects: DB writes, running the classifier, calling Claude, executing actions, final report. |
| Agent | `backend/app/agent/*` | `classifier.py` (cheap wake policy) + `main_agent.py` (Claude decision) + `tools.py` (the 5 actions) + `prompts.py`. Knows nothing about Temporal. |

## The three inference triggers

The workflow runs the main agent on exactly three triggers (per the brief):

1. **start** — first look when the workflow begins.
2. **event / signal** — an event arrives; a cheap classifier decides if it's worth
   waking the expensive agent. Human instructions also wake it.
3. **scheduled** — the sleep timer expires; a routine check.

Between triggers the workflow sits in `workflow.wait_condition(..., timeout=…)`,
which is Temporal's durable sleep. It wakes on a signal **or** the timeout,
whichever comes first.

## Wake vs. sleep (the classifier)

Every incoming event first hits `classifier.py` — a rule-based policy (instant,
free, deterministic). It maps event type → importance and compares that to the
supervisor's `wakeup_aggressiveness`. Only "important enough" events wake the main
agent; the rest are logged and the workflow keeps sleeping. Two extras:
**unknown events escalate** (never silently ignored), and the main agent can emit
**wake-up guidance** that the classifier honours on later events.

## Memory & timeline

- **Timeline** = the `activity_log` table: every event, wake/sleep decision, agent
  reasoning, action, instruction, and the final report, in order. This is the
  audit trail the UI renders.
- **Memory** = `runs.memory_summary`: a short rolling summary the agent rewrites
  each time it thinks. We only ever send the agent the memory + the last ~12
  timeline rows, which is the "simple context compaction" the brief asks for.

## Completion is workflow-owned

The AI can *recommend* closing, but it cannot end the workflow. The workflow
finishes only on explicit rules: a **terminal event** (`delivered`), a **manual
terminate** signal, or a **max age** cutoff. Then it runs one final agent pass to
produce the summary/actions/learnings/feedback and completes.

## Reliability

Because state lives in Temporal, the workflow survives worker restarts and crashes
— it resumes exactly where it left off, still sleeping until its next wake-up. All
fragile work (DB, network, LLM) is in activities, which Temporal retries
automatically.

## Good-to-haves included

- **Agent-generated wake-up guidance** feeding the classifier.
- **Unknown-event escalation.**
- **`continue_as_new`** to recycle history on very long-lived orders
  (`CONTINUE_AS_NEW_AFTER` iterations), carrying memory/guidance/instructions/
  pending events into the fresh run.
