from __future__ import annotations

import time
from typing import Any

from .config import settings
from .db import record_call
from .guardrails import (
    enforce_token_budget,
    is_timeout_error,
    is_transient_error,
    make_trace,
    redact_secrets,
    validate_model_text,
)
from .providers import anthropic_client

TOOLS = [
    {
        "name": "word_count",
        "description": "Count whitespace-separated words in text.",
        "input_schema": {
            "type": "object",
            "properties": {"text": {"type": "string", "maxLength": 20000}},
            "required": ["text"],
            "additionalProperties": False,
        },
    }
]


def word_count(text: str) -> str:
    if not isinstance(text, str) or len(text) > 20000:
        raise ValueError("Invalid word_count input")
    return str(len(text.split()))


def run_tool_agent(run_id: str, prompt: str, traces: list[dict[str, Any]]) -> dict[str, Any]:
    if not isinstance(prompt, str):
        raise ValueError("Invalid prompt input: expected string.")
    enforce_token_budget(run_id, "tools", prompt, settings.max_input_tokens, traces)

    client = anthropic_client()
    messages: list[dict[str, Any]] = [{"role": "user", "content": prompt}]
    all_tool_uses: list[dict[str, Any]] = []
    all_tool_results: list[dict[str, Any]] = []

    for hop in range(settings.max_hops):
        response = None
        attempts_made = 0
        started = time.perf_counter()

        for attempt in range(2):
            attempts_made = attempt + 1
            started = time.perf_counter()
            try:
                response = client.messages.create(
                    model=settings.anthropic_model,
                    max_tokens=512,
                    system="Use word_count when asked to count words. You are precise.",
                    tools=TOOLS,
                    messages=messages,
                )
                break
            except Exception as exc:
                latency_ms = int((time.perf_counter() - started) * 1000)
                if is_timeout_error(exc):
                    traces.append(
                        make_trace(
                            run_id,
                            "tools",
                            "timeout",
                            {
                                "provider": "anthropic",
                                "timeout_seconds": settings.call_timeout_seconds,
                                "attempt": attempts_made,
                                "latency_ms": latency_ms,
                            },
                        )
                    )
                if not is_transient_error(exc) or attempt >= 1:
                    safe_error = redact_secrets(
                        f"Claude tool request failed after {attempts_made} attempt(s): {type(exc).__name__}: {exc}"
                    )
                    record_call(
                        run_id,
                        {
                            "provider": "anthropic",
                            "model": settings.anthropic_model,
                            "latency_ms": latency_ms,
                            "stop_reason": None,
                            "outcome": "failed",
                        },
                    )
                    traces.append(
                        make_trace(
                            run_id,
                            "tools",
                            "provider_call",
                            {
                                "provider": "anthropic",
                                "model": settings.anthropic_model,
                                "latency_ms": latency_ms,
                                "outcome": "failed",
                                "attempts": attempts_made,
                                "error": safe_error,
                            },
                        )
                    )
                    raise RuntimeError(safe_error) from exc
                delay = 0.15 * (2**attempt)
                traces.append(
                    make_trace(
                        run_id,
                        "tools",
                        "retry",
                        {
                            "attempt": attempt + 1,
                            "delay_seconds": delay,
                            "reason": type(exc).__name__,
                        },
                    )
                )
                time.sleep(delay)

        assert response is not None
        latency = int((time.perf_counter() - started) * 1000)
        record_call(
            run_id,
            {
                "provider": "anthropic",
                "model": settings.anthropic_model,
                "latency_ms": latency,
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens,
                "stop_reason": response.stop_reason,
                "outcome": "success",
            },
        )
        traces.append(
            make_trace(
                run_id,
                "tools",
                "provider_call",
                {
                    "provider": "anthropic",
                    "model": settings.anthropic_model,
                    "latency_ms": latency,
                    "input_tokens": response.usage.input_tokens,
                    "output_tokens": response.usage.output_tokens,
                    "stop_reason": response.stop_reason,
                    "outcome": "success",
                },
            )
        )

        messages.append({"role": "assistant", "content": response.content})

        if response.stop_reason == "end_turn":
            text = "".join(
                block.text for block in response.content if getattr(block, "type", "") == "text"
            )
            try:
                validated_text = validate_model_text(text)
            except ValueError as exc:
                traces.append(
                    make_trace(run_id, "tools", "validation_failed", {"reason": str(exc)})
                )
                return {
                    "status": "quarantined",
                    "stop_reason": "end_turn",
                    "response": None,
                    "error": str(exc),
                    "validation": "quarantined",
                    "tool_uses": all_tool_uses,
                    "tool_results": all_tool_results,
                    "hop_count": hop + 1,
                }
            return {
                "status": "live",
                "stop_reason": "end_turn",
                "response": validated_text,
                "validation": "passed",
                "tool_uses": all_tool_uses,
                "tool_results": all_tool_results,
                "hop_count": hop + 1,
            }

        if response.stop_reason == "max_tokens":
            return {
                "status": "incomplete",
                "stop_reason": "max_tokens",
                "response": "",
                "validation": "truncated",
                "tool_uses": all_tool_uses,
                "tool_results": all_tool_results,
                "hop_count": hop + 1,
            }

        if response.stop_reason != "tool_use":
            return {
                "status": "failed",
                "stop_reason": response.stop_reason,
                "response": "",
                "validation": "failed",
                "tool_uses": all_tool_uses,
                "tool_results": all_tool_results,
                "hop_count": hop + 1,
            }

        results = []
        for block in response.content:
            if getattr(block, "type", "") != "tool_use":
                continue
            if (
                block.name != "word_count"
                or not isinstance(block.input, dict)
                or set(block.input) != {"text"}
            ):
                traces.append(
                    make_trace(
                        run_id,
                        "tools",
                        "tool_rejected",
                        {"tool_use_id": getattr(block, "id", None), "name": getattr(block, "name", None)},
                    )
                )
                raise ValueError("Tool request rejected by allow-list/schema validation.")
            content = word_count(block.input["text"])
            tool_result = {"type": "tool_result", "tool_use_id": block.id, "content": content}
            all_tool_uses.append({"id": block.id, "name": block.name, "input": block.input})
            all_tool_results.append(tool_result)
            results.append(tool_result)
            traces.append(
                make_trace(
                    run_id,
                    "tools",
                    "tool_execution",
                    {
                        "tool_use_id": block.id,
                        "name": block.name,
                        "validated": True,
                        "result": content,
                    },
                )
            )

        if not results:
            raise ValueError("tool_use stop reason contained no tool_use blocks.")
        messages.append({"role": "user", "content": results})

    traces.append(make_trace(run_id, "tools", "hop_limit", {"max_hops": settings.max_hops}))
    return {
        "status": "incomplete",
        "stop_reason": "hop_limit",
        "response": "hop limit reached",
        "validation": "incomplete",
        "tool_uses": all_tool_uses,
        "tool_results": all_tool_results,
        "hop_count": settings.max_hops,
    }
