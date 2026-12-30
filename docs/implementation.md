# Implementation Guide

This document details how each Topic 14 assessment task and safety guardrail is implemented in the codebase.

## 1. Task Implementations

### Task 1 — SDK Setup (`task: "sdk"`)
- **Provider call (`backend/app/providers.py`):** `claude_text()` calls `client.messages.create(model=..., max_tokens=..., system=system, messages=[{"role": "user", "content": prompt}])`. The `system` instruction is passed as a **top-level parameter**, never as a `role: "system"` message inside `messages`.
- **Orchestration (`backend/app/tasks.py`):**
  - Defaults missing/`null` prompt to `"Reply with the word ready."`.
  - Enforces `enforce_token_budget(..., min(5000, settings.max_input_tokens), traces)`.
  - Calls `_call()` with bounded retry + timeout + `record_call()`.
  - Validates response text with `validate_model_text()`. Empty/whitespace text is quarantined (`status="quarantined"`, `validation="quarantined"`, `response=None`) with a `validation_failed` trace event.
  - Returns `response`, `stop_reason`, `input_tokens`, `output_tokens`, `latency_ms`, `system_parameter="top-level"`, and `validation`.
- **Demo mode:** Returns `"status": "simulated"`, `"system_parameter": "top-level"`, `"validation": "passed"`.

### Task 2 — Tool Use (`task: "tools"`)
- **Schema & implementation (`backend/app/tools.py`):**
  - Allow-listed single tool: `word_count` with strict JSON Schema (`type: object`, `properties: {text: {type: string, maxLength: 20000}}`, `required: ["text"]`, `additionalProperties: false`).
  - `word_count(text)` rejects non-strings and strings > 20,000 characters with `ValueError`.
- **Bounded agent loop (`run_tool_agent`):**
  - Enforces `enforce_token_budget(run_id, "tools", prompt, settings.max_input_tokens, traces)`.
  - Loops up to `settings.max_hops` (default `5`).
  - Each turn invokes `client.messages.create(..., tools=TOOLS, system=..., messages=messages)` with up to 2 attempts (1 exponential-backoff retry on transient errors).
  - Non-transient errors fail after **1 attempt** (accurate `attempts_made`), emit `provider_call` failure trace (redacted), and record the failed call in SQLite.
  - On `tool_use`, verifies: (a) tool name is `"word_count"`, (b) `input` is a `dict` with exact key set `{"text"}`, (c) at least one `tool_use` block exists. Violations emit `tool_rejected` and raise `ValueError`.
  - Appends matching `{"type": "tool_result", "tool_use_id": block.id, "content": content}` blocks to the next `user` turn.
  - On `end_turn`, validates text with `validate_model_text()` (quarantining empty output).
  - On `max_tokens`, returns `status="incomplete"`, `validation="truncated"`.
  - When `max_hops` is exhausted, emits `hop_limit` trace and returns `status="incomplete"`, `stop_reason="hop_limit"`.

### Task 3 — Stop Reasons (`task: "stop"`)
- Explicitly maps provider `stop_reason` values in `backend/app/tasks.py` and logs a `stop_reason_branch` trace event:

| `stop_reason` | `branch` | Returned `status` | DB `runs.status` | `validation` |
|---|---|---|---|---|
| `end_turn` (valid text) | `complete` | `live` | `completed` | `passed` |
| `end_turn` (empty/whitespace) | `complete` | `quarantined` | `failed` | `quarantined` |
| `max_tokens` | `incomplete` | `incomplete` | `incomplete` | `truncated` |
| `tool_use` | `continue_tool_cycle` | `live` | `completed` | `action_required` |
| Any other value | `unknown` | `quarantined` | `failed` | `quarantined` |
| Provider call failed | `error` | `failed` | `failed` | `failed` |

### Task 4 — Long Context (`task: "long_context"`)
- Estimates tokens conservatively via `estimate_tokens(document)` (`(len + 3) // 4`).
- Enforces two bounds before calling Claude:
  1. **Upper budget:** `> settings.max_input_tokens` (default `120,000`) emits `budget_rejected` trace and rejects.
  2. **Minimum target:** `< 100,000` emits `validation_rejected` trace and rejects.
- On success, reports:
  - `estimated_input_tokens`
  - `provider_input_tokens` (actual usage reported by Anthropic)
  - `output_tokens`
  - `latency_ms`
  - `cost_usd` computed via `calculate_cost_usd()` using `ANTHROPIC_INPUT_COST_PER_MTOK` (`3.0` default) and `ANTHROPIC_OUTPUT_COST_PER_MTOK` (`15.0` default)
  - `pricing_per_mtok` and `cost_note` documenting the rate source
  - Validated `summary` (quarantined if empty)
- In demo mode or on failure, `cost_usd` is `null` (never fabricated).

### Task 5 — Cross-Vendor Diff (`task: "comparison"`)
- Runs the exact same **10 prompts** (`PROMPTS` in `backend/app/tasks.py`) against both Anthropic (`claude_text`) and OpenAI (`openai_text`).
- Classifies each prompt row accurately:
  - `same` — both succeeded and trimmed outputs match
  - `different` — both succeeded and outputs differ
  - `unavailable` — one or both provider calls failed
- Builds both structured `summary` statistics (`total_prompts`, `anthropic_succeeded`, `openai_succeeded`, `same_count`, `different_count`, `unavailable_count`, `avg_claude_latency_ms`, `avg_openai_latency_ms`) and a formatted `markdown_table`.
- Sets run status accurately:
  - `live` (`completed`) when all 20 calls succeed
  - `partial` (`completed`) when some calls succeed and some fail
  - `failed` (`failed`) when zero calls succeed

## 2. Guardrails & Trace Events (`backend/app/guardrails.py`)

| Guardrail | Mechanism | Trace Event |
|---|---|---|
| **Step limit** | `settings.max_hops` cap in `run_tool_agent()` | `hop_limit` |
| **Timeout** | `timeout=settings.call_timeout_seconds` passed to both SDKs (`max_retries=0`) | `timeout` |
| **Retry** | Capped at 2 total attempts (1 retry) with exponential delay `0.15 * 2^attempt`; transient errors only (`APIConnectionError`, `APITimeoutError`, `RateLimitError`, `InternalServerError`) | `retry` |
| **Token budget** | `enforce_token_budget()` rejects requests over configured budget before SDK call | `budget_rejected` |
| **Validation** | `validate_model_text()` rejects empty/non-string outputs; `word_count` & schema checks reject malformed tool calls | `validation_failed`, `validation_rejected`, `tool_rejected` |
| **Secret hygiene** | Env-only keys; `redact_secrets()` strips `sk-ant-*`, `sk-*`, and `Bearer *` tokens across `main.py`, `tasks.py`, and `tools.py` | Applied to all stored/logged error strings |

## 3. All Structured Trace Events

Every trace event contains `timestamp`, `run_id`, `task`, and `event`, plus event-specific fields:
- `mode` — marks offline demo runs (`"mode": "simulated"`)
- `provider_call` — provider, model, latency, tokens, stop reason, outcome, attempts
- `timeout` — provider, timeout seconds, attempt, latency
- `retry` — provider, attempt, delay seconds, error class name
- `budget_rejected` — estimated tokens, configured budget
- `validation_rejected` — estimated tokens, minimum required
- `validation_failed` — reason for quarantined output
- `tool_use` / `tool_result` (demo) and `tool_execution` / `tool_rejected` (live) — `tool_use_id`, name, validation status, result
- `hop_limit` — `max_hops`
- `stop_reason_branch` — `stop_reason`, mapped `branch`

## 4. Run Status Mapping (`backend/app/main.py`)

`perform_run()` maps task result statuses to persisted `runs.status` and `runs.error`:
- `failed` or `quarantined` → DB `status = "failed"`, `error = result.get("error")`
- `incomplete` → DB `status = "incomplete"`, `error = result.get("error")`
- `live`, `partial`, `simulated` → DB `status = "completed"`, `error = None`
- Unhandled exception → DB `status = "failed"`, `error = redact_secrets(str(exc))`

Every run (success or failure) writes a sanitized JSON artifact to `<ROOT>/<ARTIFACT_DIR>/<run_id>.json`.

## 5. Frontend Implementation (`frontend/app.js`)

- Escapes all dynamic text via `esc()` before inserting into the DOM.
- Fetches `/api/health` and `/api/tasks` on boot to render provider-key counts (`0 / 2`, `1 / 2`, `2 / 2`) and the 5 task cards.
- Shows the `document` textarea + live rough token counter only for `long_context`, and the `prompt` textarea for the other four tasks.
- Submits `POST /api/runs`, polls `GET /api/runs/{id}` every 1 second while `status === "running"`, renders formatted JSON results and trace timeline, refreshes recent runs, and enables artifact export via `/api/runs/{id}/artifact`.
