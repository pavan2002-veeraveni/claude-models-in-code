from __future__ import annotations

import os
from dataclasses import dataclass

# Vercel Functions have a read-only bundle filesystem; only /tmp is writable.
_IS_VERCEL = bool(os.getenv("VERCEL"))
_DEFAULT_DB_URL = "sqlite:////tmp/topic14.db" if _IS_VERCEL else "sqlite:///./data/topic14.db"
_DEFAULT_ARTIFACT_DIR = "/tmp/artifacts" if _IS_VERCEL else "artifacts"


def _env_int(name: str, default: int, minimum: int = 1) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    value = int(raw)
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum}; got {value}")
    return value


def _env_float(name: str, default: float, minimum: float = 0.0) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    value = float(raw)
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum}; got {value}")
    return value


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv("DATABASE_URL") or _DEFAULT_DB_URL
    anthropic_api_key: str | None = os.getenv("ANTHROPIC_API_KEY") or None
    openai_api_key: str | None = os.getenv("OPENAI_API_KEY") or None
    anthropic_model: str = os.getenv("ANTHROPIC_MODEL") or "claude-sonnet-4-20250514"
    openai_model: str = os.getenv("OPENAI_MODEL") or "gpt-4.1-mini"
    max_hops: int = _env_int("MAX_HOPS", 5, minimum=1)
    call_timeout_seconds: float = _env_float("CALL_TIMEOUT_SECONDS", 20.0, minimum=0.1)
    max_input_tokens: int = _env_int("MAX_INPUT_TOKENS", 120000, minimum=1)
    artifact_dir: str = os.getenv("ARTIFACT_DIR") or _DEFAULT_ARTIFACT_DIR
    anthropic_input_cost_per_mtok: float = _env_float("ANTHROPIC_INPUT_COST_PER_MTOK", 3.0)
    anthropic_output_cost_per_mtok: float = _env_float("ANTHROPIC_OUTPUT_COST_PER_MTOK", 15.0)
    openai_input_cost_per_mtok: float = _env_float("OPENAI_INPUT_COST_PER_MTOK", 0.40)
    openai_output_cost_per_mtok: float = _env_float("OPENAI_OUTPUT_COST_PER_MTOK", 1.60)


settings = Settings()
