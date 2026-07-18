# How It Works — a plain-language tour (read this before your call)

This file explains the whole system in normal English, file by file, with the
*why* and the *alternative we didn't pick*. If you read only one doc, read this
one. You'll be able to answer any "why did you do it this way?" question.

---

## 0. The one-sentence version

For each order we start a little computer program (a **Temporal workflow**) that
stays alive for the order's whole life, mostly sleeping, and wakes up occasionally
to ask an AI "anything I should do?" — then does it, remembers it, and sleeps again
until the order is delivered.

---

## 1. Why Temporal at all? (the core insight)

A normal web request is: request → do work → respond → **the program dies**. That's
fine for something that takes 50 milliseconds. But an order lives for days. Events
(payment, shipping, complaints) trickle in over time, and we must **remember
everything so far** each time a new one arrives.

You *could* fake this with a database + a cron job that re-reads everything every
few minutes. That's the **alternative**, and it's painful: you hand-write all the
"where was I?" logic, you handle crashes yourself, and timers are fiddly.

**Temporal** gives us a program that can `sleep` for hours and wake up exactly
where it left off — even if the server restarts. It remembers its own variables.
That's the whole reason the brief mandates it, and why the evaluators care about
"Temporal usage" and "long-running workflow modeling."

**Analogy:** the workflow is a person asleep. Someone calls their name (an event),
they wake, deal with it, and go back to sleep. They're the *same* person the whole
time — they don't get reborn on every event.

---

## 2. The pieces and how they talk

```
You (browser)  →  Next.js UI  →  FastAPI  →  Temporal  →  Worker → (Claude + Postgres)
```

- **Next.js (frontend/)** — the screens you click.
- **FastAPI (backend/app/main.py)** — a thin messenger. It saves things to the
  database and tells Temporal "start a workflow" or "here's a new event." It never
  thinks; it just relays. *Why thin?* The brief explicitly says the backend
  shouldn't do AI reasoning — keeping layers separate is what they grade.
- **Temporal server** — the engine that stores workflows and their timers.
- **Worker (backend/app/temporal/worker.py)** — the process that actually *runs*
  your workflow code. Temporal the server just schedules; the worker executes.
  *This is the #1 gotcha:* if the worker isn't running, nothing happens.
- **Postgres** — remembers supervisors, runs, and the timeline.
- **Claude** — the "brain" that decides what to do.

---

## 3. Workflow vs. Activity — the rule you must know

Temporal splits code into two kinds:

- **Workflow code** must be *deterministic*: if it re-runs, it must do the exact
  same thing. So it is **not allowed** to touch the database, call the internet, or
  call an LLM (those give different answers each time).
- **Activity code** is where all that "messy" stuff goes. Activities can hit
  Postgres, call Claude, etc. If one fails, Temporal automatically retries it.

So our design is: **the workflow decides *what* to do; activities *do* it.**

- `workflows.py` = the decision-maker (sleep, wake, "run the agent now").
- `activities.py` = the do-er (write to DB, call Claude, execute an action).

*Alternative:* put everything in one place. Temporal forbids it — the workflow
sandbox would crash on a database import. This split is required, not optional.

---

## 4. Walking the actual flow of one event

Say a `shipment_delayed` event arrives. Here's the chain:

1. **UI** button → `POST /api/runs/{id}/events` on **FastAPI**.
2. FastAPI sends a **Temporal signal** (`submit_event`) to that order's workflow.
   A *signal* is just "a message delivered into a running workflow." (`main.py`)
3. The **workflow** is asleep in `wait_condition(...)`. The signal wakes it early.
4. It runs the **classifier** activity (`handle_incoming_event`): a cheap rule that
   says "shipment_delayed is *high* importance → wake the real agent." It also
   writes the event and this decision to the timeline. (`classifier.py`,
   `activities.py`)
5. Because the classifier said "wake," the workflow runs the **main agent**
   activity (`run_agent`): it gathers memory + recent timeline + the event, sends
   them to **Claude**, and gets back a decision: *reasoning, actions, new memory,
   how long to sleep.* (`main_agent.py`, `prompts.py`)
6. The agent chose, say, `message_logistics_team`. The workflow runs the
   **execute_action** activity, which "sends" it (mocked) and stores it as an
   activity record. (`tools.py`, `activities.py`)
7. The workflow updates its sleep timer to what the agent asked for and goes back
   to sleep. The UI, polling every 2 seconds, shows all of this appear live.

If instead a *boring* event arrives (`payment_confirmed`), step 4's classifier says
"low importance → stay asleep," we log it, and skip the expensive Claude call. **That
saved LLM call is the entire point of having a classifier.**

---

## 5. The three triggers (memorize these for the call)

The agent thinks on exactly three occasions:

1. **start** — right when the workflow begins.
2. **event/signal** — an important event (or a human instruction) arrives.
3. **scheduled** — the sleep timer runs out; a routine "anything changed?" check.

This is straight from the brief, and our loop in `workflows.py` implements all
three. The scheduled one is the `except asyncio.TimeoutError:` branch — i.e. "no
signal came, the timer fired, do a routine check."

---

## 6. Memory and timeline (two different things)

- **Timeline** = *everything that happened*, in order. It's the `activity_log`
  table and the list you see in the UI. Nothing is thrown away.
- **Memory** = a *short summary* the agent rewrites each time (e.g. "Customer
  upset, shipment delayed once, logistics contacted, awaiting delivery.").

Why both? If we sent Claude the entire history every time, it'd get expensive and
slow. Instead we send the short memory + only the last ~12 timeline rows. The brief
calls this "simple context compaction," and says a fancy memory system is *not*
needed — so we deliberately kept it simple. *Alternative:* vector database /
retrieval — explicitly listed as **out of scope**, so we skipped it to save time.

---

## 7. Who decides the order is finished?

Deliberately **not** the AI. The brief is strict here: "the workflow should not end
only because the AI decides to end it." So completion happens only on:

- a **terminal event** (`delivered`), or
- you click **Terminate**, or
- a **max age** safety timeout.

The agent can *suggest* closing (a `recommend_close` flag we log), but the workflow
owns the decision. Then it does one **final agent pass** to write the report:
summary, important actions, learnings, feedback.

---

## 8. The 5 actions (and why they're "mocked")

The agent can call: `message_fulfillment_team`, `message_payments_team`,
`message_logistics_team`, `message_customer`, `create_internal_note`. They don't
really send emails — each just creates a record in the timeline. The brief says
real integrations are out of scope, so mocking is the *correct* choice, not a
shortcut. Adding a 6th action later = one entry in `tools.py`. That's the
"extensibility" they grade.

---

## 9. The two "good-to-haves" we added

1. **Agent-generated wake-up guidance:** the agent can say "for this order, treat
   `customer_message_received` as urgent," and the classifier will obey it next
   time. (Shows the agent tuning its own gatekeeper.)
2. **`continue_as_new`:** if an order lives *really* long, the workflow hands off
   to a fresh copy of itself, carrying its memory forward, so Temporal's internal
   history doesn't grow forever. Real production Temporal pattern.

We skipped the other good-to-haves (richer analytics, multiple fancy templates) on
purpose — the brief says a small, clean, working system beats a big broken one.

---

## 10. Cheat-sheet: which file does what

| File | In one line |
| --- | --- |
| `docker-compose.yml` | Boots Temporal + Postgres + Temporal UI. |
| `backend/app/main.py` | The REST API; relays UI ↔ Temporal ↔ DB. |
| `backend/app/db.py` | All Postgres reads/writes. |
| `backend/app/temporal/workflows.py` | The long-running sleep/wake brain-stem. |
| `backend/app/temporal/activities.py` | The side-effect "hands" (DB, Claude, actions). |
| `backend/app/temporal/worker.py` | The process that runs the two files above. |
| `backend/app/agent/classifier.py` | Cheap "should I wake the agent?" rule. |
| `backend/app/agent/main_agent.py` | Calls Claude, returns a decision. |
| `backend/app/agent/prompts.py` | The words we send Claude. |
| `backend/app/agent/tools.py` | The 5 business actions. |
| `backend/app/scripts/event_generator.py` | Fires a realistic event sequence for demos. |
| `frontend/app/page.tsx` | Dashboard (create template, start run, list runs). |
| `frontend/app/runs/[id]/page.tsx` | Run detail (timeline, controls, final report). |

---

## 11. Likely interview questions & short answers

- **"Why one workflow per order?"** Each order has independent state and lifetime;
  isolating them makes reasoning, retries, and cleanup simple.
- **"What if the server crashes mid-order?"** Temporal replays the workflow from
  its stored history; it resumes asleep at the same point. No data loss.
- **"Why a separate classifier instead of always calling the LLM?"** Cost and speed.
  Most events are routine; waking a paid LLM for each is wasteful. The classifier is
  instant and free.
- **"How does the agent 'sleep'?"** `workflow.wait_condition(pred, timeout=…)` — a
  durable timer that also wakes early if a signal arrives.
- **"Where's the memory?"** A short rolling summary on the run row, rewritten by the
  agent each pass; full history stays in the activity_log timeline.
- **"Why can't the AI end the workflow?"** Safety and correctness — completion is a
  business rule (terminal event / manual / max age), not a model whim.
