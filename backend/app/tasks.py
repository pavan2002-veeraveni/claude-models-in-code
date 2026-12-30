from __future__ import annotations

import time
from typing import Any

from .config import settings
from .db import record_call
from .guardrails import (
    calculate_cost_usd,
    enforce_token_budget,
    estimate_tokens,
    is_timeout_error,
    is_transient_error,
    make_trace,
    redact_secrets,
    validate_model_text,
)
from .providers import claude_text, openai_text

TASKS: list[dict[str, str]] = [
    {"id": "sdk", "name": "SDK setup", "description": "Use messages.create with a top-level system parameter."},
    {"id": "tools", "name": "Tool use", "description": "Handle tool_use blocks and matching tool_result blocks."},
    {"id": "stop", "name": "Stop reasons", "description": "Branch explicitly on end_turn, max_tokens, and tool_use."},
    {"id": "long_context", "name": "Long context", "description": "Run a document task and report tokens, latency, and cost."},
    {"id": "comparison", "name": "Cross-vendor diff", "description": "Compare the same ten prompts across both vendors."},
]

PROMPTS: list[str] = [
    "Summarize the benefits of explicit input validation in one sentence.",
    "Explain exponential backoff in one sentence.",
    "Name two fields a model call trace should record.",
    "What should happen when an output fails schema validation?",
    "Why should an API key stay on the server?",
    "Explain the difference between a timeout and a retry.",
    "Name one reason to version benchmark prompts.",
    "What does a tool result ID link to?",
    "Give one limitation of estimating token count from characters.",
    "Name one metric useful for comparing model runs.",
]

# Backwards-compatible alias for callers/tests importing _trace from app.tasks
_trace = make_trace


def _call(
    run_id: str,
    task: str,
    provider: str,
    prompt: str,
    traces: list[dict[str, Any]],
) -> dict[str, Any]:
    """Call a provider with per-request timeout and at most one exponential-backoff retry."""
    fn = claude_text if provider == "anthropic" else openai_text
    error: Exception | None = None
    started = time.perf_counter()
    attempts_made = 0

    for attempt in range(2):
        attempts_made = attempt + 1
        started = time.perf_counter()
        try:
            result = fn(prompt)
            result["outcome"] = "success"
            result["attempts"] = attempts_made
            record_call(run_id, result)
            traces.append(
                make_trace(
                    run_id,
                    task,
                    "provider_call",
                    {
                        k: result.get(k)
                        for k in (
                            "provider",
                            "model",
                            "latency_ms",
                            "input_tokens",
                            "output_tokens",
                            "stop_reason",
                            "outcome",
                            "attempts",
                        )
                    },
                )
            )
            return result
        except Exception as exc:
            error = exc
            latency_ms = int((time.perf_counter() - started) * 1000)
            if is_timeout_error(exc):
                traces.append(
                    make_trace(
                        run_id,
                        task,
                        "timeout",
                        {
                            "provider": provider,
                            "timeout_seconds": settings.call_timeout_seconds,
                            "attempt": attempts_made,
                            "latency_ms": latency_ms,
                        },
                    )
                )
            # Do not repeat auth/configuration or validation failures.
            if not is_transient_error(exc) or attempt >= 1:
                break
            delay = 0.15 * (2**attempt)
            time.sleep(delay)
            traces.append(
                make_trace(
                    run_id,
                    task,
                    "retry",
                    {
                        "provider": provider,
                        "attempt": attempt + 1,
                        "delay_seconds": delay,
                        "reason": type(exc).__name__,
                    },
                )
            )

    failed = {
        "provider": provider,
        "model": settings.anthropic_model if provider == "anthropic" else settings.openai_model,
        "latency_ms": int((time.perf_counter() - started) * 1000),
        "outcome": "failed",
        "attempts": attempts_made,
        "error": redact_secrets(str(error)),
    }
    record_call(run_id, failed)
    traces.append(
        make_trace(
            run_id,
            task,
            "provider_call",
            {k: failed.get(k) for k in ("provider", "model", "latency_ms", "outcome", "attempts")}
            | {"error": failed["error"]},
        )
    )
    return failed


def execute(run_id: str, task: str, data: dict[str, Any], mode: str) -> dict[str, Any]:
    traces: list[dict[str, Any]] = []
    result = _demo_task(run_id, task, data, traces) if mode == "demo" else _live_task(run_id, task, data, traces)
    result["traces"] = traces
    return result


def _demo_task(run_id: str, task: str, data: dict[str, Any], traces: list[dict[str, Any]]) -> dict[str, Any]:
    traces.append(make_trace(run_id, task, "mode", {"mode": "simulated", "notice": "No provider API was called."}))
    if task == "sdk":
        result: dict[str, Any] = {
            "status": "simulated",
            "system_parameter": "top-level",
            "conversation_roles": ["user"],
            "sample": "Live Claude credentials are not configured; SDK behavior shown by unit tests.",
        }
    elif task == "tools":
        call_id = "toolu_demo_01"
        traces.extend([
            make_trace(run_id, task, "tool_use", {"tool_use_id": call_id, "name": "word_count", "input_valid": True}),
            make_trace(run_id, task, "tool_result", {"tool_use_id": call_id, "content": "5"}),
        ])
        result = {
            "status": "simulated",
            "tool_use": {"id": call_id, "name": "word_count", "input": {"text": "count these five demo words"}},
            "tool_result": {"type": "tool_result", "tool_use_id": call_id, "content": "5"},
            "hop_count": 2,
        }
    elif task == "stop":
        result = {
            "status": "simulated",
            "branches": {
                "end_turn": "return validated text",
                "max_tokens": "return incomplete status",
                "tool_use": "execute registered tool and continue",
            },
        }
    elif task == "long_context":
        text = data.get("document") or ""
        estimated = estimate_tokens(text) if text else 1
        result = {
            "status": "simulated",
            "mode": "offline preview",
            "character_count": len(text),
            "estimated_tokens": estimated,
            "meets_100k_token_target": estimated >= 100000,
            "latency_ms": 0,
            "cost_usd": None,
            "note": "Offline preview; upload a real document and configure ANTHROPIC_API_KEY for measured provider usage and cost.",
        }
    elif task == "comparison":
        rows = [
            {
                "index": i + 1,
                "prompt": p,
                "claude": "Not run: credentials unavailable",
                "openai": "Not run: credentials unavailable",
                "difference": "unavailable",
            }
            for i, p in enumerate(PROMPTS)
        ]
        result = {
            "status": "simulated",
            "prompts": rows,
            "summary": {
                "total_prompts": len(PROMPTS),
                "anthropic_succeeded": 0,
                "openai_succeeded": 0,
                "same_count": 0,
                "different_count": 0,
                "unavailable_count": len(PROMPTS),
                "match_rate": None,
                "difference_rate": None,
                "avg_claude_latency_ms": None,
                "avg_openai_latency_ms": None,
                "latency_delta_ms": None,
            },
            "markdown_table": _build_comparison_table(rows),
            "note": "No provider calls were made. Enable both provider keys for a live comparison.",
        }
    else:
        raise ValueError("Unknown task")
    result["validation"] = "passed"
    return result


def _build_comparison_table(rows: list[dict[str, Any]]) -> str:
    lines = [
        "| # | Prompt | Claude stop | OpenAI stop | Claude ms | OpenAI ms | Diff |",
        "|---:|---|---|---|---:|---:|---|",
    ]
    for row in rows:
        prompt_short = row["prompt"].replace("|", "\\|")[:55]
        c_stop = row.get("claude_stop_reason") or "-"
        o_stop = row.get("openai_stop_reason") or "-"
        c_ms = row.get("claude_latency_ms") if row.get("claude_latency_ms") is not None else "-"
        o_ms = row.get("openai_latency_ms") if row.get("openai_latency_ms") is not None else "-"
        lines.append(
            f"| {row['index']} | {prompt_short} | {c_stop} | {o_stop} | {c_ms} | {o_ms} | {row['difference']} |"
        )
    return "\n".join(lines)


def _live_task(run_id: str, task: str, data: dict[str, Any], traces: list[dict[str, Any]]) -> dict[str, Any]:
    handlers = {
        "sdk": _live_sdk,
        "tools": _live_tools,
        "stop": _live_stop,
        "long_context": _live_long_context,
        "comparison": _live_comparison,
    }
    handler = handlers.get(task)
    if handler is None:
        raise ValueError("Unknown task")
    return handler(run_id, data, traces)


def _live_sdk(run_id: str, data: dict[str, Any], traces: list[dict[str, Any]]) -> dict[str, Any]:
    prompt = data.get("prompt") or "Reply with the word ready."
    enforce_token_budget(run_id, "sdk", prompt, min(5000, settings.max_input_tokens), traces)
    response = _call(run_id, "sdk", "anthropic", prompt, traces)
    if response["outcome"] != "success":
        return {
            "status": "failed",
            "response": None,
            "error": response.get("error"),
            "stop_reason": None,
            "system_parameter": "top-level",
            "validation": "failed",
        }
    try:
        validated_text = validate_model_text(response.get("text"))
    except ValueError as exc:
        traces.append(make_trace(run_id, "sdk", "validation_failed", {"reason": str(exc)}))
        return {
            "status": "quarantined",
            "response": None,
            "error": str(exc),
            "stop_reason": response.get("stop_reason"),
            "system_parameter": "top-level",
            "validation": "quarantined",
        }
    return {
        "status": "live",
        "response": validated_text,
        "stop_reason": response.get("stop_reason"),
        "input_tokens": response.get("input_tokens"),
        "output_tokens": response.get("output_tokens"),
        "latency_ms": response.get("latency_ms"),
        "system_parameter": "top-level",
        "validation": "passed",
    }


def _live_tools(run_id: str, data: dict[str, Any], traces: list[dict[str, Any]]) -> dict[str, Any]:
    from .tools import run_tool_agent

    prompt = data.get("prompt") or "Count the words: reliable agents validate tool inputs."
    return run_tool_agent(run_id, prompt, traces)


def _live_stop(run_id: str, data: dict[str, Any], traces: list[dict[str, Any]]) -> dict[str, Any]:
    prompt = data.get("prompt") or "Reply briefly: ready."
    enforce_token_budget(run_id, "stop", prompt, min(5000, settings.max_input_tokens), traces)
    response = _call(run_id, "stop", "anthropic", prompt, traces)
    if response["outcome"] != "success":
        traces.append(make_trace(run_id, "stop", "stop_reason_branch", {"stop_reason": None, "branch": "error"}))
        return {
            "status": "failed",
            "stop_reason": None,
            "branch": "error",
            "response": None,
            "error": response.get("error"),
            "validation": "failed",
        }
    reason = response.get("stop_reason")
    branch = {
        "end_turn": "complete",
        "max_tokens": "incomplete",
        "tool_use": "continue_tool_cycle",
    }.get(reason, "unknown")
    traces.append(make_trace(run_id, "stop", "stop_reason_branch", {"stop_reason": reason, "branch": branch}))

    if branch == "complete":
        try:
            validated_text = validate_model_text(response.get("text"))
        except ValueError as exc:
            traces.append(make_trace(run_id, "stop", "validation_failed", {"reason": str(exc)}))
            return {
                "status": "quarantined",
                "stop_reason": reason,
                "branch": branch,
                "response": None,
                "error": str(exc),
                "validation": "quarantined",
            }
        return {"status": "live", "stop_reason": reason, "branch": branch, "response": validated_text, "validation": "passed"}
    if branch == "incomplete":
        return {"status": "incomplete", "stop_reason": reason, "branch": branch, "response": response.get("text") or "", "validation": "truncated"}
    if branch == "continue_tool_cycle":
        return {"status": "live", "stop_reason": reason, "branch": branch, "response": response.get("text") or "", "validation": "action_required"}
    return {
        "status": "quarantined",
        "stop_reason": reason,
        "branch": "unknown",
        "response": None,
        "error": f"Unexpected stop_reason: {reason}",
        "validation": "quarantined",
    }


def _live_long_context(run_id: str, data: dict[str, Any], traces: list[dict[str, Any]]) -> dict[str, Any]:
    document = data.get("document") or ""
    estimated_doc = enforce_token_budget(run_id, "long_context", document, settings.max_input_tokens, traces)
    if estimated_doc < 100000:
        traces.append(
            make_trace(
                run_id,
                "long_context",
                "validation_rejected",
                {"estimated_tokens": estimated_doc, "minimum_required": 100000},
            )
        )
        raise ValueError(
            f"Long context task requires at least 100,000 estimated tokens; received about {estimated_doc}."
        )
    full_prompt = "Analyze this document and summarize its key themes:\n" + document
    response = _call(run_id, "long_context", "anthropic", full_prompt, traces)
    if response["outcome"] != "success":
        return {
            "status": "failed",
            "estimated_input_tokens": estimated_doc,
            "provider_input_tokens": None,
            "output_tokens": None,
            "latency_ms": response.get("latency_ms"),
            "cost_usd": None,
            "error": response.get("error"),
            "validation": "failed",
        }
    cost_usd = calculate_cost_usd(
        response.get("input_tokens"),
        response.get("output_tokens"),
        settings.anthropic_input_cost_per_mtok,
        settings.anthropic_output_cost_per_mtok,
    )
    try:
        validated_summary = validate_model_text(response.get("text"))
        validation = "passed"
        status = "live"
    except ValueError as exc:
        traces.append(make_trace(run_id, "long_context", "validation_failed", {"reason": str(exc)}))
        validated_summary = None
        validation = "quarantined"
        status = "quarantined"
    return {
        "status": status,
        "estimated_input_tokens": estimated_doc,
        "provider_input_tokens": response.get("input_tokens"),
        "output_tokens": response.get("output_tokens"),
        "latency_ms": response.get("latency_ms"),
        "cost_usd": cost_usd,
        "pricing_per_mtok": {
            "input": settings.anthropic_input_cost_per_mtok,
            "output": settings.anthropic_output_cost_per_mtok,
        },
        "cost_note": (
            "Estimated from provider-reported token usage and configured per-MTok rates "
            "(override via ANTHROPIC_INPUT_COST_PER_MTOK / ANTHROPIC_OUTPUT_COST_PER_MTOK)."
            if cost_usd is not None
            else "Provider did not return token counts; cost could not be calculated."
        ),
        "summary": validated_summary,
        "validation": validation,
    }


def _live_comparison(run_id: str, data: dict[str, Any], traces: list[dict[str, Any]]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    a_latencies: list[int] = []
    o_latencies: list[int] = []
    same_count = 0
    different_count = 0
    unavailable_count = 0
    a_ok = 0
    o_ok = 0

    for i, prompt in enumerate(PROMPTS):
        a = _call(run_id, "comparison", "anthropic", prompt, traces)
        o = _call(run_id, "comparison", "openai", prompt, traces)
        a_success = a.get("outcome") == "success" and isinstance(a.get("text"), str)
        o_success = o.get("outcome") == "success" and isinstance(o.get("text"), str)
        if a_success:
            a_ok += 1
            if a.get("latency_ms") is not None:
                a_latencies.append(a["latency_ms"])
        if o_success:
            o_ok += 1
            if o.get("latency_ms") is not None:
                o_latencies.append(o["latency_ms"])

        if a_success and o_success:
            if a["text"].strip() == o["text"].strip():
                diff = "same"
                same_count += 1
            else:
                diff = "different"
                different_count += 1
        else:
            diff = "unavailable"
            unavailable_count += 1

        rows.append({
            "index": i + 1,
            "prompt": prompt,
            "claude": a.get("text") if a_success else a.get("error"),
            "openai": o.get("text") if o_success else o.get("error"),
            "claude_latency_ms": a.get("latency_ms"),
            "openai_latency_ms": o.get("latency_ms"),
            "claude_stop_reason": a.get("stop_reason"),
            "openai_stop_reason": o.get("stop_reason"),
            "claude_outcome": a.get("outcome"),
            "openai_outcome": o.get("outcome"),
            "difference": diff,
        })

    total_ok = a_ok + o_ok
    if total_ok == 0:
        status = "failed"
        validation = "failed"
    elif total_ok < len(PROMPTS) * 2:
        status = "partial"
        validation = "passed"
    else:
        status = "live"
        validation = "passed"

    compared = same_count + different_count
    avg_claude = round(sum(a_latencies) / len(a_latencies), 1) if a_latencies else None
    avg_openai = round(sum(o_latencies) / len(o_latencies), 1) if o_latencies else None
    summary = {
        "total_prompts": len(PROMPTS),
        "anthropic_succeeded": a_ok,
        "openai_succeeded": o_ok,
        "same_count": same_count,
        "different_count": different_count,
        "unavailable_count": unavailable_count,
        "match_rate": round(same_count / compared, 3) if compared else None,
        "difference_rate": round(different_count / compared, 3) if compared else None,
        "avg_claude_latency_ms": avg_claude,
        "avg_openai_latency_ms": avg_openai,
        "latency_delta_ms": round(avg_claude - avg_openai, 1) if avg_claude is not None and avg_openai is not None else None,
    }
    return {
        "status": status,
        "validation": validation,
        "prompts": rows,
        "summary": summary,
        "markdown_table": _build_comparison_table(rows),
        "error": "All provider calls failed; verify ANTHROPIC_API_KEY and OPENAI_API_KEY." if status == "failed" else None,
    }
