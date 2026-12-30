from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./data/topic14.db")
    anthropic_api_key: str | None = os.getenv("ANTHROPIC_API_KEY")
    openai_api_key: str | None = os.getenv("OPENAI_API_KEY")
    anthropic_model: str = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-20250514")
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")
    max_hops: int = int(os.getenv("MAX_HOPS", "5"))
    call_timeout_seconds: float = float(os.getenv("CALL_TIMEOUT_SECONDS", "20"))
    max_input_tokens: int = int(os.getenv("MAX_INPUT_TOKENS", "120000"))
    artifact_dir: str = os.getenv("ARTIFACT_DIR", "artifacts")
    anthropic_input_cost_per_mtok: float = float(
        os.getenv("ANTHROPIC_INPUT_COST_PER_MTOK", "3.0")
    )
    anthropic_output_cost_per_mtok: float = float(
        os.getenv("ANTHROPIC_OUTPUT_COST_PER_MTOK", "15.0")
    )
    openai_input_cost_per_mtok: float = float(
        os.getenv("OPENAI_INPUT_COST_PER_MTOK", "0.40")
    )
    openai_output_cost_per_mtok: float = float(
        os.getenv("OPENAI_OUTPUT_COST_PER_MTOK", "1.60")
    )


settings = Settings()
