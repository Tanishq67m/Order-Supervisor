"""
db.py  -  All Postgres access lives here.

Design choice: a single asyncpg connection POOL shared by the whole process.
Both the FastAPI app AND the Temporal activities import from here, so there is
exactly one way to talk to the database. Activities (not the workflow) are the
only place Temporal allows database I/O, which is why the write helpers below
are called from activities.py, never from the workflow itself.
"""
from __future__ import annotations

import json
import pathlib
from typing import Any, Optional

import asyncpg

from app.config import settings

# Module-level pool. Created once at startup, reused everywhere.
_pool: Optional[asyncpg.Pool] = None

# asyncpg wants "postgres://" not "postgresql://" — normalise it.
_DSN = settings.database_url.replace("postgresql://", "postgres://", 1)

_SCHEMA_PATH = pathlib.Path(__file__).parent / "schema.sql"


async def get_pool() -> asyncpg.Pool:
    """Return the shared pool, creating it (and the schema) on first use."""
    global _pool
    if _pool is None:
        _pool = await asyncpg.create_pool(dsn=_DSN, min_size=1, max_size=10)
        await _init_schema(_pool)
    return _pool


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


async def _init_schema(pool: asyncpg.Pool) -> None:
    """Apply schema.sql. It uses IF NOT EXISTS so this is safe every startup."""
    sql = _SCHEMA_PATH.read_text()
    async with pool.acquire() as conn:
        await conn.execute(sql)


# ---------------------------------------------------------------------------
# Small helpers. asyncpg returns Records; we convert to plain dicts and decode
# JSON columns so the rest of the app deals only with normal Python objects.
# ---------------------------------------------------------------------------
_JSON_COLUMNS = {
    "available_actions", "order_context", "final_output", "payload",
}


def _row_to_dict(row: Optional[asyncpg.Record]) -> Optional[dict]:
    if row is None:
        return None
    d = dict(row)
    for k, v in d.items():
        # asyncpg gives JSONB back as a string; decode the ones we know about.
        if k in _JSON_COLUMNS and isinstance(v, str):
            d[k] = json.loads(v)
    return d


# ---------------------------------------------------------------------------
# Supervisors
# ---------------------------------------------------------------------------
async def create_supervisor(data: dict) -> dict:
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO supervisors
                (name, base_instruction, available_actions, wakeup_aggressiveness,
                 default_wakeup_seconds, model, max_age_seconds)
            VALUES ($1, $2, $3::jsonb, $4, $5, $6, $7)
            RETURNING *
            """,
            data["name"],
            data["base_instruction"],
            json.dumps(data.get("available_actions", [])),
            data.get("wakeup_aggressiveness", "balanced"),
            data.get("default_wakeup_seconds", 60),
            data.get("model", settings.agent_model),
            data.get("max_age_seconds", 86400),
        )
    return _row_to_dict(row)


async def list_supervisors() -> list[dict]:
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM supervisors ORDER BY created_at DESC")
    return [_row_to_dict(r) for r in rows]


async def get_supervisor(sup_id: str) -> Optional[dict]:
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM supervisors WHERE id = $1", sup_id)
    return _row_to_dict(row)


# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------
async def create_run(data: dict) -> dict:
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO runs
                (supervisor_id, order_id, workflow_id, order_context, status)
            VALUES ($1, $2, $3, $4::jsonb, 'starting')
            RETURNING *
            """,
            data["supervisor_id"],
            data["order_id"],
            data["workflow_id"],
            json.dumps(data.get("order_context", {})),
        )
    return _row_to_dict(row)


async def list_runs() -> list[dict]:
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT r.*, s.name AS supervisor_name
            FROM runs r JOIN supervisors s ON s.id = r.supervisor_id
            ORDER BY r.created_at DESC
            """
        )
    return [_row_to_dict(r) for r in rows]


async def get_run(run_id: str) -> Optional[dict]:
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT r.*, s.name AS supervisor_name, s.base_instruction
            FROM runs r JOIN supervisors s ON s.id = r.supervisor_id
            WHERE r.id = $1
            """,
            run_id,
        )
    return _row_to_dict(row)


async def update_run_state(run_id: str, **fields: Any) -> None:
    """Patch selected columns on a run (status, memory_summary, sleep_state, ...)."""
    if not fields:
        return
    allowed = {
        "status", "memory_summary", "sleep_state", "next_wakeup_at",
        "wakeup_guidance", "final_output",
    }
    sets, values = [], []
    i = 1
    for key, value in fields.items():
        if key not in allowed:
            continue
        if key == "final_output":
            sets.append(f"{key} = ${i}::jsonb")
            values.append(json.dumps(value))
        else:
            sets.append(f"{key} = ${i}")
            values.append(value)
        i += 1
    sets.append("updated_at = now()")
    values.append(run_id)
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            f"UPDATE runs SET {', '.join(sets)} WHERE id = ${i}", *values
        )


# ---------------------------------------------------------------------------
# Activity log (the timeline)
# ---------------------------------------------------------------------------
async def log_activity(
    run_id: str, kind: str, name: str, summary: str = "", payload: dict | None = None
) -> dict:
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO activity_log (run_id, kind, name, summary, payload)
            VALUES ($1, $2, $3, $4, $5::jsonb)
            RETURNING *
            """,
            run_id, kind, name, summary, json.dumps(payload or {}),
        )
    return _row_to_dict(row)


async def get_timeline(run_id: str) -> list[dict]:
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM activity_log WHERE run_id = $1 ORDER BY ts ASC, id ASC",
            run_id,
        )
    return [_row_to_dict(r) for r in rows]
