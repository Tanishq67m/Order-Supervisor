# 🧭 Order Supervisor

> A long-running **AI supervisor** that watches a single e-commerce order from
> creation to delivery. Each order runs as its own **durable Temporal workflow**
> that mostly *sleeps* — waking on important events (or on a schedule), reasoning
> with an LLM, taking business actions, keeping a memory + timeline, and producing
> a final report when the order ends.

Built for the "Order Supervisor" assignment. The emphasis is exactly where the
brief asks: **system design, Temporal usage, agent orchestration, and a small but
polished end-to-end product.**

**Stack:** Next.js (App Router) + Tailwind · FastAPI (Python) · Temporal Python
SDK · PostgreSQL · Anthropic Claude as the agent brain.

---

> 📖 **Master Document:** For a comprehensive overview of the architecture and engineering design, please see the [Notion Master Document](https://app.notion.com/p/Order-Supervisor-Architecture-Engineering-Design-Document-3a012c01eeee8068b288ff0a0ffb16af?source=copy_link).

---

## Why this is interesting (the core idea)

A normal web request lives for milliseconds: request → work → response → the
process dies. But an **order lives for days** and receives updates over time
(payment, shipping, complaints). The hard part is *remembering everything so far*
every time a new event arrives — surviving restarts and crashes along the way.

That is precisely what **Temporal** gives us: a program that can `sleep` for hours
and wake up exactly where it left off, with its variables intact, even across
deploys. So we model **one long-running workflow per order** that behaves like a
person who mostly sleeps and wakes only when needed.

```mermaid
flowchart LR
    S1["🟢 Workflow start"] --> AGENT
    S2["📩 Signal / event<br/>(passes classifier)"] --> AGENT
    S3["⏰ Scheduled wake-up<br/>(sleep timer fires)"] --> AGENT
    AGENT["🧠 Main agent inference"] --> OUT["actions · new memory · sleep duration · reasoning"]
```

The agent runs on exactly **three triggers**: workflow start, an incoming
signal/event, and a scheduled wake-up. Between them it sleeps.

---

## Architecture

```mermaid
flowchart TB
    subgraph Client
        UI["Next.js UI · Tailwind<br/>localhost:3000"]
    end
    subgraph Backend["Python backend"]
        API["FastAPI · orchestration layer<br/>localhost:8000"]
        WORKER["Temporal Worker<br/>runs workflow + activities"]
    end
    subgraph Temporal["Temporal (Docker)"]
        TS["Temporal Server<br/>localhost:7233"]
        TUI["Temporal Web UI<br/>localhost:8080"]
    end
    subgraph Brain["Agent runtime"]
        CLS["Classifier<br/>cheap wake policy"]
        AGT["Main Agent<br/>Claude"]
    end
    DB[("PostgreSQL<br/>supervisors · runs · activity_log")]

    UI -- "REST" --> API
    API -- "start / signal / query" --> TS
    API -- "read/write" --> DB
    TS <-- "poll & execute" --> WORKER
    WORKER -- "activities do all I/O" --> DB
    WORKER --> CLS
    WORKER --> AGT
    AGT -- "messages API" --> CLAUDE["Anthropic Claude"]
    TS -.-> TUI
```

**Two design rules drive everything:**

1. **One durable workflow per order** — born at creation, alive until a terminal
   state. It orchestrates; it does not think.
2. **Hard split between orchestration and thinking** — Temporal waits/wakes/
   retries/remembers (deterministic, no I/O); the agent decides actions. They talk
   only through small dataclasses, so the LLM is swappable and workflow logic never
   changes when you change models.

> Full set of diagrams (lifecycle, event sequence, classifier, completion rules,
> data model) → [`DIAGRAMS.md`](./DIAGRAMS.md).
> Plain-language deep-dive → [`HOW_IT_WORKS.md`](./HOW_IT_WORKS.md).
> One-page design note → [`ARCHITECTURE.md`](./ARCHITECTURE.md).

---

## What it does (feature checklist)

- ✅ **One Temporal workflow per order**, kept alive until a terminal state.
- ✅ **Events delivered as Temporal signals** (`order_created`, `payment_failed`,
  `shipment_delayed`, `delivered`, `refund_requested`, …).
- ✅ **Three inference triggers** — start, signal, scheduled wake-up.
- ✅ **Sleep / wake** via durable timers; wakes early on signals.
- ✅ **Lightweight classifier** decides whether an event is worth waking the
  (expensive) main agent — routine events are logged and ignored.
- ✅ **5 business actions** (`message_fulfillment_team`, `message_payments_team`,
  `message_logistics_team`, `message_customer`, `create_internal_note`), each
  stored as an activity record.
- ✅ **Memory + timeline** with simple context compaction (rolling summary + last N
  events sent to the LLM).
- ✅ **Per-run instructions** added to a live run ("prioritize speed", "escalate on
  delay").
- ✅ **Pause / resume / terminate** via signals.
- ✅ **Workflow-owned completion** (terminal event / manual / max age — never the AI
  alone) followed by a **final report**: summary, actions, learnings, feedback.
- ✅ **Event generator**: both a UI panel and a CLI script.

### Beyond the brief (differentiators)

- 🌟 **Agent-generated wake-up guidance** — the main agent teaches its own
  classifier which future events to treat as urgent for this order.
- 🌟 **Unknown-event escalation** — an unrecognized event type is never silently
  ignored; it escalates by default.
- 🌟 **`continue_as_new`** — recycles Temporal history for very long-lived orders,
  carrying memory/guidance/instructions/pending events into a fresh run.
- 🌟 **Graceful LLM fallback** — a deterministic rule-based agent keeps the demo
  working even with no API key; the LLM is fully swappable.
- 🌟 **Live workflow query** — the UI can read the running workflow's in-memory
  state directly (Temporal query), separate from the DB snapshot.
- 🌟 **Durability demo** — kill and restart the worker mid-order; the run resumes
  asleep with zero state loss.

---

## Run it in 4 steps

**Prerequisites:** Docker · Python 3.10+ · Node 18+ · an Anthropic API key
(`sk-ant-…`). *(No key? It still runs — the agent falls back to a rule-based mode.)*

### 1) Start Temporal + Postgres (Docker)

```bash
cd order-supervisor
docker compose up -d
```

Wait ~30s. Confirm the Temporal UI loads at **http://localhost:8080**.

### 2) Backend — worker + API (two terminals)

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                  # paste your ANTHROPIC_API_KEY into .env
```

```bash
# Terminal A — the Temporal worker (runs the workflow + activities)
python -m app.temporal.worker
# Terminal B — the FastAPI server (the UI talks to this)
uvicorn app.main:app --reload --port 8000
```

> ⚠️ The **worker must be running** or workflows start but never progress. Keep
> Terminal A open for the whole demo.

Optional: seed a ready-made template → `python -m app.scripts.seed_supervisor`

### 3) Frontend

```bash
cd frontend
npm install
cp .env.local.example .env.local
npm run dev
```

Open **http://localhost:3000**.

### 4) Drive a demo

1. Create a supervisor template → start an order run → open it.
2. Click `payment_confirmed` (classifier keeps it **asleep** — saves an LLM call).
3. Click `shipment_delayed` (classifier **wakes** the agent → it messages
   logistics).
4. Watch the **sleep → scheduled wake-up** on the timeline and in the Temporal UI.
5. Add a live instruction; then send `delivered` (or **Terminate**) to end the run
   and see the **final report**.

Prefer the command line? Fire a whole realistic sequence:

```bash
cd backend && source .venv/bin/activate
python -m app.scripts.event_generator <RUN_ID> --fast   # RUN_ID is in the run URL
```

---

## Ports

| Thing            | URL                     |
| ---------------- | ----------------------- |
| Frontend         | http://localhost:3000   |
| Backend API      | http://localhost:8000   |
| Temporal Web UI  | http://localhost:8080   |
| Postgres         | localhost:5432          |
| Temporal gRPC    | localhost:7233          |

**Demo tuning:** real orders sleep for hours; `MAX_SLEEP_SECONDS` in `backend/.env`
(default 120s) and the seeded template's 30s sleep keep sleeps short enough to see
on video.

---

## Project structure

```
order-supervisor/
├─ docker-compose.yml         # Temporal + Postgres + Temporal UI
├─ infra/initdb.sql           # creates the app database
├─ backend/
│  └─ app/
│     ├─ main.py              # FastAPI — REST + Temporal client (orchestration only)
│     ├─ db.py, schema.sql    # Postgres access + schema
│     ├─ config.py, models.py
│     ├─ agent/               # the "brain" (knows nothing about Temporal)
│     │  ├─ classifier.py     # cheap wake/sleep policy
│     │  ├─ main_agent.py     # Claude decision + graceful fallback
│     │  ├─ prompts.py, tools.py, types.py
│     ├─ temporal/            # the "engine"
│     │  ├─ workflows.py      # the long-running sleep/wake workflow  ← core
│     │  ├─ activities.py     # all side effects (DB, Claude, actions)
│     │  ├─ worker.py, shared.py
│     └─ scripts/             # seed_supervisor.py · event_generator.py
└─ frontend/
   └─ app/                    # dashboard + run detail (App Router, Tailwind)
```

---

## API (matches the suggested design)

`POST /api/supervisors` · `GET /api/supervisors/{id}` · `POST /api/runs` ·
`GET /api/runs` · `GET /api/runs/{run_id}` · `GET /api/runs/{run_id}/state`
(live workflow query) · `POST /api/runs/{run_id}/events` ·
`.../instructions` · `.../interrupt` · `.../resume` · `.../terminate`

---

## How evaluation criteria are met

| They grade | Where to look |
| --- | --- |
| Architecture & clarity | Layered split (API / workflow / activities / agent); `ARCHITECTURE.md` |
| Temporal usage | `workflows.py` — signals, queries, durable timers, `continue_as_new` |
| Long-running modeling | Sleep/wake loop, workflow-owned completion, max-age safety |
| Signal handling | `submit_event`, `add_instruction`, `pause/resume/terminate` |
| Agent orchestration | `main_agent.py` + classifier gate + wake-up guidance |
| Memory/timeline | `activity_log` timeline + rolling `memory_summary` + compaction |
| Frontend usability | Live dashboard + run detail with timeline, controls, final report |
| Documentation | This README + `DIAGRAMS.md` + `HOW_IT_WORKS.md` + `DEMO_SCRIPT.md` |

---

## Troubleshooting

- **UI says "can't reach backend"** → is `uvicorn` running on :8000?
- **Run stuck on "starting"** → the **worker** (Terminal A) isn't running.
- **Final report is generic** → `ANTHROPIC_API_KEY` isn't set; fallback mode is on.
- **Reset everything** → `docker compose down -v`, then start over.
