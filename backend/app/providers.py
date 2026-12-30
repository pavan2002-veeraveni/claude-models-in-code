from __future__ import annotations

import time
from typing import Any

from .config import settings


def anthropic_client() -> Any:
    if not settings.anthropic_api_key:
        raise RuntimeError("ANTHROPIC_API_KEY is not configured; live Claude calls are unavailable.")
    try:
        import anthropic
    except ImportError as exc:
        raise RuntimeError("Install the pinned Anthropic SDK to enable live Claude calls.") from exc
    return anthropic.Anthropic(api_key=settings.anthropic_api_key, timeout=settings.call_timeout_seconds, max_retries=0)


def openai_client() -> Any:
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is not configured; live OpenAI calls are unavailable.")
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RuntimeError("Install the pinned OpenAI SDK to enable live OpenAI calls.") from exc
    return OpenAI(api_key=settings.openai_api_key, timeout=settings.call_timeout_seconds, max_retries=0)


def claude_text(prompt: str, system: str = "You are a precise assessment agent.", max_tokens: int = 512) -> dict[str, Any]:
    client = anthropic_client()
    started = time.perf_counter()
    response = client.messages.create(model=settings.anthropic_model, max_tokens=max_tokens,
        system=system, messages=[{"role": "user", "content": prompt}])
    text = "".join(block.text for block in response.content if getattr(block, "type", "") == "text")
    return {"text": text, "stop_reason": response.stop_reason, "input_tokens": response.usage.input_tokens,
            "output_tokens": response.usage.output_tokens, "latency_ms": int((time.perf_counter()-started)*1000),
            "provider": "anthropic", "model": settings.anthropic_model}


def openai_text(prompt: str, system: str = "You are a precise assessment agent.", max_tokens: int = 512) -> dict[str, Any]:
    client = openai_client()
    started = time.perf_counter()
    response = client.responses.create(model=settings.openai_model, instructions=system, input=prompt,
                                       max_output_tokens=max_tokens)
    usage = getattr(response, "usage", None)
    return {"text": response.output_text, "stop_reason": getattr(response, "status", None) or "completed", "input_tokens": getattr(usage, "input_tokens", None),
            "output_tokens": getattr(usage, "output_tokens", None), "latency_ms": int((time.perf_counter()-started)*1000),
            "provider": "openai", "model": settings.openai_model}
