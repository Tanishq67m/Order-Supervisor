"""
seed_supervisor.py  -  Insert one ready-to-use supervisor template so you don't
have to create one by hand before the first demo.

Run (from the backend/ folder, with the venv active and Postgres up):
    python -m app.scripts.seed_supervisor

You can also just create templates in the UI — this is only a convenience.
"""
from __future__ import annotations

import asyncio

from app import db
from app.models import BUSINESS_ACTIONS


async def main() -> None:
    sup = await db.create_supervisor(
        {
            "name": "Default Order Supervisor",
            "base_instruction": (
                "You supervise a single e-commerce order end to end. Keep the "
                "customer informed, resolve payment and shipping problems by "
                "contacting the right internal team, and escalate anything unusual. "
                "Stay quiet when everything is on track."
            ),
            "available_actions": list(BUSINESS_ACTIONS),
            "wakeup_aggressiveness": "balanced",
            "default_wakeup_seconds": 30,   # short so demos show sleep -> wake fast
            "max_age_seconds": 3600,
        }
    )
    print("Created supervisor:")
    print("  id  :", sup["id"])
    print("  name:", sup["name"])
    await db.close_pool()


if __name__ == "__main__":
    asyncio.run(main())
