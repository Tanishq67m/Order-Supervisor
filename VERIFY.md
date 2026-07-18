# ✅ Verify Everything Works — from the very first command

Run these **in order**. Each step says the **command**, the **expected result**,
and **what it means if it fails**. If a step passes, move on. If you finish all of
them, your project is fully working and ready to record.

You'll use **4 terminals**. I'll label them: **[infra]**, **[worker]**, **[api]**,
**[web]**. Keep [worker], [api], [web] open the whole time.

---

## Step 0 — Prerequisites

```bash
docker --version        # expect: Docker version 20+  (and Docker Desktop running)
python3 --version       # expect: Python 3.10 or newer
node --version          # expect: v18 or newer
```

❌ If any is missing/old → install it before continuing. If `docker` errors with
"Cannot connect to the Docker daemon", **open Docker Desktop** and wait for it to
say "Running".

---

## Step 1 — Start Temporal + Postgres  **[infra]**

```bash
cd order-supervisor
docker compose up -d
docker compose ps
```

✅ **Expect:** three services `Up` — `os_postgres`, `os_temporal`, `os_temporal_ui`.
(First run pulls images and takes ~1–2 min.)

❌ If a container is `Restarting` or `Exited`, view logs:
`docker compose logs temporal` / `docker compose logs postgres`.
Most common cause: port already in use → stop whatever uses 5432/7233/8080.

---

## Step 2 — Confirm Temporal is alive

Open **http://localhost:8080** in a browser.

✅ **Expect:** the Temporal Web UI loads, showing the `default` namespace and an
(empty) list of workflows.

❌ If it doesn't load, wait 30s and retry — the server takes a moment on first boot.

---

## Step 3 — Confirm both databases exist

```bash
docker exec -it os_postgres psql -U temporal -c "\l"
```

✅ **Expect:** the list includes both `temporal` **and** `order_supervisor`.

❌ If `order_supervisor` is missing, the init script didn't run (usually because the
volume was created on an older compose). Fix: `docker compose down -v` then
`docker compose up -d` (this wipes and recreates).

---

## Step 4 — Backend: install + configure

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate          
pip install -r requirements.txt
cp .env.example .env
```

Now **edit `.env`** and set your provider. For OpenAI (recommended):

```
LLM_PROVIDER=openai
OPENAI_API_KEY=sk-...your key...
OPENAI_MODEL=gpt-4o-mini
```

✅ **Expect:** `pip install` finishes with no red errors.

Quick self-check that the backend code is intact:

```bash
python -c "import app.main, app.temporal.workflows, app.temporal.activities; print('backend OK')"
```

✅ **Expect:** `backend OK`.

---

## Step 5 — Start the worker  **[worker]**

```bash
# in backend/, venv active
python -m app.temporal.worker
```

✅ **Expect** these log lines:
```
Connected to Temporal at localhost:7233
Worker started on task queue 'order-supervisor'. Waiting for work...
```

❌ If it errors on connect → Temporal isn't up (redo Step 1/2).
❌ If it errors on Postgres → check `DATABASE_URL` in `.env`.

> 🔴 Leave this terminal running. **No worker = workflows never progress** (runs get
> stuck on "starting"). This is the single most common mistake.

---

## Step 6 — Start the API  **[api]**

```bash
cd backend && source .venv/bin/activate
uvicorn app.main:app --reload --port 8000
```

Then, in any terminal:

```bash
curl http://localhost:8000/api/health
```

✅ **Expect:** `{"ok":true}`.

---

## Step 7 — (Optional) seed a supervisor

```bash
cd backend && source .venv/bin/activate
python -m app.scripts.seed_supervisor
```

✅ **Expect:** `Created supervisor:` with an `id`.

---

## Step 8 — Start the frontend  **[web]**

```bash
cd frontend
npm install
cp .env.local.example .env.local
rm -rf .next            # clears any stale build so the new dark UI shows
npm run dev
```

Open **http://localhost:3000**.

✅ **Expect:** the **dark** dashboard (slate background, monospace accents, a "live"
dot in the header). If you see a light/white theme, you're running an old copy —
recopy `frontend/app/` and rerun `rm -rf .next && npm run dev`, then hard-refresh
(Cmd/Ctrl+Shift+R).

---

## Step 9 — End-to-end smoke test (the real proof)

Do this in the **UI** (easiest) or via curl. UI version:

1. **Create a supervisor** (Step 1 card) → it appears under "Supervisor templates".
2. **Start an order run** (Step 2 card) → a row appears in "Runs" with status
   `starting`, then quickly `awake` → `sleeping`.
   - ✅ If it stays on `starting` forever → the **worker** isn't running (Step 5).
3. **Open the run.** In the Temporal UI (:8080) you should now see a workflow
   `order-ORD-...` that is **Running**.
4. Click **`payment_confirmed`**. On the timeline:
   - ✅ Expect an `event` row **and** a `wakeup_decision` row saying *stay asleep*
     (routine event → no LLM call).
5. Click **`shipment_delayed`**. On the timeline:
   - ✅ Expect `event` → `wakeup_decision: wake` → `reasoning` → an `action`
     (`message_logistics_team`).
   - ✅ If your LLM key works, the `reasoning` text is a real sentence. If it says
     *"LLM unavailable … used built-in rule-based logic"*, your key/provider is off
     (see Step 10).
6. Watch the **scheduled wake-up**: within ~30s a new `reasoning: agent_scheduled`
   row appears **with no event** — that's trigger #3.
7. Type an **instruction** ("VIP customer, prioritize speed") → Add. Expect an
   `instruction` row and the agent reacting on its next pass.
8. Click **`delivered`** (or **Terminate**). The run flips to `completed` /
   `terminated` and a **Final report** panel appears (summary / actions / learnings
   / feedback).
   - ✅ In the Temporal UI the workflow now shows **Completed**.

If all 8 happened, **the system is fully working.** 🎉

---

## Step 10 — Confirm the LLM is really being used (not fallback)

If step 9.5's reasoning said "LLM unavailable", check:

```bash
grep -E "LLM_PROVIDER|OPENAI_API_KEY|OPENAI_MODEL" backend/.env
```

- `LLM_PROVIDER` must be `openai`, and `OPENAI_API_KEY` must be a real key.
- After editing `.env`, **restart the worker** (Ctrl+C in [worker], run it again) —
  the worker reads `.env` at startup.
- Verify your OpenAI key independently:
  ```bash
  cd backend && source .venv/bin/activate
  python -c "import os,openai; openai.OpenAI(api_key=os.getenv('OPENAI_API_KEY')).models.list(); print('OpenAI key OK')"
  ```
  ✅ Expect `OpenAI key OK`. ❌ An auth error means the key/billing is the problem,
  not the app.

> Even if the key never works, the app still demos end-to-end via the rule-based
> fallback — that's graceful degradation, not a failure.

---

## Step 11 — Durability test (optional flex for the video)

While a run is `sleeping`:

1. Go to **[worker]** and press **Ctrl+C** (kill the worker).
2. Wait a few seconds. Restart it: `python -m app.temporal.worker`.

✅ **Expect:** the run continues exactly where it was — still asleep, memory intact,
then wakes on schedule. Nothing is lost. This is the headline Temporal guarantee.

---

## Quick failure → cause table

| Symptom | Most likely cause |
| --- | --- |
| Run stuck on `starting` | **Worker not running** (Step 5) |
| UI: "can't reach backend" | API not running on :8000 (Step 6) |
| Temporal UI won't load | Temporal still booting, or port 8080 taken (Step 1/2) |
| `order_supervisor` DB missing | Old volume → `docker compose down -v` then up |
| Reasoning says "LLM unavailable" | Wrong/blank key or `LLM_PROVIDER` (Step 10) |
| Light theme still showing | Old frontend copy / stale `.next` (Step 8) |
