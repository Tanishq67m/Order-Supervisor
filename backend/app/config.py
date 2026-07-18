
from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

# Load variables from a local .env file into the process environment, if present.
load_dotenv()


@dataclass(frozen=True)
class Settings:
    # --- LLM provider selection ---
    # "openai" or "anthropic". Switch providers with ONE env var, no code changes.
    llm_provider: str = os.getenv("LLM_PROVIDER", "openai").lower()

    # --- Anthropic ---
    anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "")
    agent_model: str = os.getenv("AGENT_MODEL", "claude-3-5-haiku-latest")

    # --- OpenAI ---
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

    classifier_use_llm: bool = os.getenv("CLASSIFIER_USE_LLM", "false").lower() == "true"

    # --- Postgres ---
    database_url: str = os.getenv(
        "DATABASE_URL",
        "postgresql://temporal:temporal@localhost:5432/order_supervisor",
    )

    # --- Temporal ---
    temporal_host: str = os.getenv("TEMPORAL_HOST", "localhost:7233")
    temporal_namespace: str = os.getenv("TEMPORAL_NAMESPACE", "default")
    task_queue: str = os.getenv("TEMPORAL_TASK_QUEUE", "order-supervisor")

    # --- Demo tuning ---
    # Cap on how long the workflow will actually sleep, so demos stay watchable.
    max_sleep_seconds: int = int(os.getenv("MAX_SLEEP_SECONDS", "120"))


settings = Settings()
