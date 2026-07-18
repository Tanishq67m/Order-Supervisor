"""
temporal_client.py  -  A tiny cached connection to the Temporal server.

FastAPI uses this to: start workflows, send signals (events / instructions /
pause / resume), query live workflow state, and cancel (terminate) a run.
The client is created once and reused.
"""
from __future__ import annotations

from typing import Optional

from temporalio.client import Client

from app.config import settings

_client: Optional[Client] = None


async def get_client() -> Client:
    global _client
    if _client is None:
        _client = await Client.connect(
            settings.temporal_host, namespace=settings.temporal_namespace
        )
    return _client
