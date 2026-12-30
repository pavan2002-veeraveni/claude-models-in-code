from __future__ import annotations

import re
import time
from typing import Any

TRANSIENT_ERRORS = frozenset(
    {"APIConnectionError", "APITimeoutError", "RateLimitError", "InternalServerError"}
)
TIMEOUT_ERRORS = frozenset({"APITimeoutError", "TimeoutError", "ReadTimeout"})

_SECRET_PATTERN = re.compile(
    r"(?i)(sk-ant-[a-z0-9_-]+|sk-[a-z0-9_-]{12,}|bearer\s+[a-z0-9._-]{12,})"
)


def redact_secrets(message: str, max_length: int = 500) -> str:
    """Redact API keys and bearer tokens from error strings before logging/storing."""
    return _SECRET_PATTERN.sub("[REDACTED]", str(message))[:max_length]


def make_trace(run_id: str, task: str, event: str, details: dict[str, Any]) -> dict[str, Any]:
    """Create a structured JSON-serializable trace event."""
    return {"timestamp": time.time(), "run_id": run_id, "task": task, "event": event, **details}


def estimate_tokens(text: str) -> int:
    """Conservative character-based token estimate (~4 chars per token)."""
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def enforce_token_budget(
    run_id: str,
    task: str,
    text: str,
    max_tokens: int,
    traces: list[dict[str, Any]],
) -> int:
    """Reject requests whose estimated token count exceeds the configured budget."""
    estimated = estimate_tokens(text)
    if estimated > max_tokens:
        traces.append(
            make_trace(
                run_id,
                task,
                "budget_rejected",
                {"estimated_tokens": estimated, "budget": max_tokens},
            )
        )
        raise ValueError(
            f"Input rejected: estimated {estimated} tokens exceeds configured budget {max_tokens}."
        )
    return estimated


def validate_model_text(value: Any) -> str:
    """Ensure model output is a non-empty string before returning it to the caller."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Model output failed validation: expected non-empty text.")
    return value


def is_transient_error(exc: Exception) -> bool:
    return type(exc).__name__ in TRANSIENT_ERRORS


def is_timeout_error(exc: Exception) -> bool:
    return type(exc).__name__ in TIMEOUT_ERRORS


def calculate_cost_usd(
    input_tokens: int | None,
    output_tokens: int | None,
    input_rate_per_mtok: float,
    output_rate_per_mtok: float,
) -> float | None:
    """Compute estimated USD cost from provider-reported token counts and configured rates."""
    if input_tokens is None or output_tokens is None:
        return None
    cost = (input_tokens / 1_000_000) * input_rate_per_mtok + (
        output_tokens / 1_000_000
    ) * output_rate_per_mtok
    return round(cost, 6)
