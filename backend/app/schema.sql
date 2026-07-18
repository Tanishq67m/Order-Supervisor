-- =============================================================================
-- schema.sql  -  The application database (NOT Temporal's internal tables).
-- -----------------------------------------------------------------------------
-- The backend runs this automatically on startup (see db.py). It is written to
-- be safe to run many times (CREATE TABLE IF NOT EXISTS), so restarts are fine.
--
-- Three tables, deliberately simple (the brief says a single activity log is
-- acceptable):
--   supervisors  -> reusable "templates": name, base instruction, which actions
--                   are allowed, how aggressively to wake up, model, etc.
--   runs         -> one row per order being supervised. Holds the LIVE snapshot
--                   the UI reads: status, compact memory, sleep state, next
--                   wake-up time, and (at the end) the final report.
--   activity_log -> the full chronological TIMELINE for a run. Every event,
--                   wake/sleep decision, agent action, instruction, and the
--                   final output is one row here. This is our audit trail.
-- =============================================================================

-- A supervisor "template". Hardcoded/simple is fine per the brief.
CREATE TABLE IF NOT EXISTS supervisors (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name               TEXT        NOT NULL,
    base_instruction   TEXT        NOT NULL,           -- the standing mission for the agent
    available_actions  JSONB       NOT NULL DEFAULT '[]',  -- which of the 5 actions it may use
    -- How eager the agent is to wake up on minor events. The classifier reads this.
    wakeup_aggressiveness TEXT     NOT NULL DEFAULT 'balanced',  -- low | balanced | high
    default_wakeup_seconds INT     NOT NULL DEFAULT 60, -- how long to sleep when idle
    model              TEXT        NOT NULL DEFAULT 'claude-3-5-haiku-latest',
    max_age_seconds    INT         NOT NULL DEFAULT 86400, -- safety: force-complete after this
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- One row per supervised order. This is the "current state" the dashboard shows.
CREATE TABLE IF NOT EXISTS runs (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    supervisor_id  UUID        NOT NULL REFERENCES supervisors(id),
    order_id       TEXT        NOT NULL,               -- human-friendly order label
    workflow_id    TEXT        NOT NULL UNIQUE,        -- the Temporal workflow id
    order_context  JSONB       NOT NULL DEFAULT '{}',  -- e.g. customer, item, value
    status         TEXT        NOT NULL DEFAULT 'starting',
                   -- starting | awake | sleeping | paused | completed | terminated
    memory_summary TEXT        NOT NULL DEFAULT '',    -- the compact rolling memory
    sleep_state    TEXT        NOT NULL DEFAULT 'awake',   -- awake | sleeping | paused
    next_wakeup_at TIMESTAMPTZ,                        -- when the scheduled wake-up fires
    wakeup_guidance TEXT       NOT NULL DEFAULT '',    -- agent-generated hints for the classifier
    final_output   JSONB,                              -- summary/actions/learnings/feedback
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_runs_status ON runs(status);

-- The append-only timeline. Everything that happens to a run lands here.
CREATE TABLE IF NOT EXISTS activity_log (
    id         BIGSERIAL PRIMARY KEY,
    run_id     UUID        NOT NULL REFERENCES runs(id),
    ts         TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- kind classifies the row so the UI can color/icon it:
    --   event | wakeup_decision | sleep | action | reasoning | instruction |
    --   status | final | system
    kind       TEXT        NOT NULL,
    name       TEXT        NOT NULL,                   -- e.g. "shipment_delayed", "message_customer"
    summary    TEXT        NOT NULL DEFAULT '',        -- one-line human description
    payload    JSONB       NOT NULL DEFAULT '{}'       -- structured detail
);

CREATE INDEX IF NOT EXISTS idx_activity_run_ts ON activity_log(run_id, ts);
