# Topic 14 Assessment Lab

A local full stack workbench and CLI for the five Topic 14 tasks: Claude SDK setup, tool use, stop reasons, long context measurement, and a ten-prompt Claude/OpenAI comparison. The frontend is a separate static web app; the backend is FastAPI. SQLite is used for a zero-setup local database. The data-access module is isolated so a PostgreSQL adapter can replace it, but PostgreSQL is not implemented in this version.

## Architecture and workflow

`Browser UI / CLI → validation → task handler → provider adapter / explicit offline demo → output validation → SQLite run and provider-call records + sanitized JSON artifact`.

The workbench shows task selection, execution mode, provider-key availability, saved runs, result JSON, trace events, and artifact export. Live keys are read only by the backend from environment variables. Offline demo runs never call a provider and are labeled simulated. Live runs execute as in-process background tasks and the UI polls persisted status; they are not durable across a server restart. The long-context live handler requires a rough estimate of at least 100,000 tokens, reports provider-reported input/output usage and latency, and calculates an estimated USD cost using configurable per-million-token rate environment variables (`ANTHROPIC_INPUT_COST_PER_MTOK`, `ANTHROPIC_OUTPUT_COST_PER_MTOK`). Cost is left `null` when provider usage is unavailable or in offline demo mode.

## Setup

Requires Python 3.10 or newer.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item ..\.env.example ..\.env
uvicorn app.main:app --reload
```

Open <http://127.0.0.1:8000>. SQLite is created at `backend/data/topic14.db`. Optional live credentials belong in the process environment; this app does not load `.env` automatically. Do not put credentials in frontend files. Example PowerShell session setup:

```powershell
$env:ANTHROPIC_API_KEY = 'your-key-here'
$env:OPENAI_API_KEY = 'your-key-here'
```

To change the DB path, pricing, or budgets, set `DATABASE_URL`, `MAX_HOPS`, `CALL_TIMEOUT_SECONDS`, `MAX_INPUT_TOKENS`, `ANTHROPIC_INPUT_COST_PER_MTOK`, `ANTHROPIC_OUTPUT_COST_PER_MTOK`, `OPENAI_INPUT_COST_PER_MTOK`, or `OPENAI_OUTPUT_COST_PER_MTOK`. Both SDK clients set per-request timeouts with SDK retries disabled; orchestration retries transient errors at most once with exponential backoff.

## Run tasks

### Single-command CLI (`backend/`)

```powershell
python -m app.cli --task sdk --mode demo
python -m app.cli --task tools --mode demo --prompt "Count the words: reliable agents validate tool inputs."
python -m app.cli --task stop --mode demo
python -m app.cli --task long_context --mode demo --document-file path\to\document.txt
python -m app.cli --task comparison --mode demo --output ..\artifacts\comparison-demo.json
```

Replace `--mode demo` with `--mode live` once provider keys are configured in your environment.

### Browser workbench & REST API

Use the browser to choose any task, set Offline demo or Live providers, and run. The backend endpoint is `POST /api/runs` with JSON such as `{"task":"sdk","mode":"demo","prompt":"Reply ready"}`. Valid task IDs: `sdk`, `tools`, `stop`, `long_context`, and `comparison`. A saved run is available from `GET /api/runs/{id}`; download its JSON from `GET /api/runs/{id}/artifact`.

- **SDK setup:** Live mode demonstrates `messages.create` with top-level `system`.
- **Tool use:** Live mode runs an allow-listed `word_count` Claude tool loop and returns matching tool result IDs.
- **Stop reasons:** Explicitly maps `end_turn`, `max_tokens`, and `tool_use` to branches.
- **Long context:** Paste a document. The live request is rejected under 100,000 rough estimated tokens or over the configured budget. Provider input/output usage, latency, and estimated USD cost (using configurable per-MTok rates) are returned when a live call succeeds. No fabricated live token counts or costs are reported.
- **Cross-vendor diff:** Live mode sends the same ten prompts to both vendors and returns a tabulated `markdown_table`, per-prompt responses, stop reasons, latencies, difference classification (`same`, `different`, or `unavailable`), and summary counts (`match_rate`, `difference_rate`, average latencies, and `latency_delta_ms`). Missing provider credentials appear as failed calls and mark the run `partial` or `failed`.

The offline demo is for exercising UI and result flows; it is not evidence that a provider call succeeded. The sample traces under `backend/traces` are explicitly simulated examples.

## Tests & Evidence

```powershell
cd backend
python -m pytest -v
```

```text
============================= test session starts =============================
platform win32 -- Python 3.13.15, pytest-8.3.5, pluggy-1.7.0
rootdir: .../topic14-assessment-lab/backend
plugins: anyio-4.17.0
collected 58 items

tests/test_app.py::test_health_and_tasks PASSED                          [  2%]
tests/test_app.py::test_frontend_served_at_root PASSED                   [  5%]
tests/test_app.py::test_unknown_task_rejected PASSED                     [  8%]
tests/test_app.py::test_invalid_mode_rejected PASSED                     [ 11%]
tests/test_app.py::test_artifact_download_and_path_traversal_blocked PASSED [ 14%]
tests/test_app.py::test_missing_optional_prompt_and_document_do_not_crash PASSED [ 17%]
tests/test_app.py::test_sdk_live_uses_top_level_system_parameter PASSED  [ 20%]
tests/test_app.py::test_sdk_live_quarantines_empty_output PASSED         [ 22%]
tests/test_app.py::test_live_mode_without_key_fails_clearly PASSED       [ 25%]
tests/test_app.py::test_sdk_rejects_over_budget_prompt PASSED            [ 28%]
tests/test_app.py::test_demo_tool_links_result_to_use_id PASSED          [ 31%]
tests/test_app.py::test_word_count_rejects_invalid_input PASSED          [ 34%]
tests/test_app.py::test_tool_agent_full_cycle_links_tool_result_id PASSED [ 37%]
tests/test_app.py::test_tool_agent_rejects_unknown_tool_and_malformed_input PASSED [ 40%]
tests/test_app.py::test_tool_agent_enforces_hop_limit_and_logs PASSED    [ 42%]
tests/test_app.py::test_tool_agent_non_transient_error_does_not_retry_and_records_failure PASSED [ 45%]
tests/test_app.py::test_tool_agent_retries_transient_timeout_then_succeeds PASSED [ 48%]
tests/test_app.py::test_stop_reason_branches[end_turn-complete answer-completed-complete-passed] PASSED [ 51%]
tests/test_app.py::test_stop_reason_branches[max_tokens-partial ans-incomplete-incomplete-truncated] PASSED [ 54%]
tests/test_app.py::test_stop_reason_branches[tool_use--completed-continue_tool_cycle-action_required] PASSED [ 57%]
tests/test_app.py::test_stop_reason_branches[refusal--failed-unknown-quarantined] PASSED [ 60%]
tests/test_app.py::test_stop_reason_branches[end_turn-   -failed-complete-quarantined] PASSED [ 62%]
tests/test_app.py::test_long_context_requires_real_100k_estimate_in_live_mode PASSED [ 65%]
tests/test_app.py::test_long_context_rejects_over_token_budget PASSED    [ 68%]
tests/test_app.py::test_long_context_live_reports_usage_latency_and_cost PASSED [ 71%]
tests/test_app.py::test_prompt_set_is_exactly_ten PASSED                 [ 74%]
tests/test_app.py::test_comparison_live_tabulates_all_ten_prompts PASSED [ 77%]
tests/test_app.py::test_comparison_partial_and_total_failure PASSED      [ 80%]
tests/test_app.py::test_each_assessment_task_has_offline_success_preview PASSED [ 82%]
tests/test_app.py::test_call_retries_once_on_transient_timeout_then_succeeds PASSED [ 85%]
tests/test_app.py::test_call_stops_after_two_attempts_on_persistent_rate_limit PASSED [ 88%]
tests/test_app.py::test_secret_redaction_strips_api_keys_and_bearer_tokens PASSED [ 91%]
tests/test_app.py::test_no_hardcoded_api_keys_in_source_or_frontend PASSED [ 94%]
tests/test_app.py::test_cli_runs_demo_task_and_writes_artifact PASSED    [ 97%]
tests/test_app.py::test_cli_missing_document_file_returns_error PASSED   [ 60%]
tests/test_units.py::test_estimate_tokens[empty] PASSED                  [ 62%]
tests/test_units.py::test_estimate_tokens[single] PASSED                 [ 63%]
tests/test_units.py::test_estimate_tokens[exact-four] PASSED             [ 65%]
tests/test_units.py::test_estimate_tokens[five-chars] PASSED             [ 67%]
tests/test_units.py::test_estimate_tokens[100k-doc] PASSED               [ 68%]
tests/test_units.py::test_enforce_token_budget_pass_and_reject PASSED    [ 70%]
tests/test_units.py::test_validate_model_text_rejects_invalid[None] PASSED [ 72%]
tests/test_units.py::test_validate_model_text_rejects_invalid[123] PASSED [ 74%]
tests/test_units.py::test_validate_model_text_rejects_invalid[] PASSED   [ 75%]
tests/test_units.py::test_validate_model_text_rejects_invalid[   \n\t  ] PASSED [ 77%]
tests/test_units.py::test_validate_model_text_rejects_invalid[bad_value4] PASSED [ 79%]
tests/test_units.py::test_validate_model_text_accepts_non_empty PASSED   [ 81%]
tests/test_units.py::test_error_classification_and_redaction_truncation PASSED [ 82%]
tests/test_units.py::test_calculate_cost_usd_edge_cases PASSED           [ 84%]
tests/test_units.py::test_anthropic_and_openai_clients_require_keys_and_set_timeout PASSED [ 86%]
tests/test_units.py::test_claude_text_concatenates_text_blocks_and_uses_top_level_system PASSED [ 87%]
tests/test_units.py::test_openai_text_handles_usage_and_missing_status PASSED [ 89%]
tests/test_units.py::test_db_crud_and_rejects_non_sqlite PASSED          [ 91%]
tests/test_units.py::test_db_supports_in_memory_sqlite PASSED            [ 93%]
tests/test_units.py::test_word_count_whitespace_edge_cases PASSED        [ 94%]
tests/test_units.py::test_tool_agent_edge_branches PASSED                [ 96%]
tests/test_units.py::test_task_edge_cases_and_unknown_task PASSED        [ 98%]
tests/test_units.py::test_list_runs_endpoint_and_cli_live_failure_exit_code PASSED [100%]

======================== 58 passed, 1 warning in 5.91s ========================
```

### Secret Hygiene Check

```text
SCANNED_FILES=16 SECRET_HITS=0
```

Provider integration needs valid server-side keys and is not exercised by the automated offline tests.

## Security and limits

The app has no authentication and is intended for local use. Add authentication, rate limiting, and deployment hardening before exposing it to a network. CORS is open in this local scaffold. Trace data is sanitized by design and errors pass through `redact_secrets`, but user prompts/documents are stored in the local run database and should not include sensitive content. Token input sizing uses a conservative character-based estimate; only provider-reported usage is actual token evidence. Live work uses in-process background tasks, so a production deployment should replace them with a durable worker queue.

## Additional Comments & Fixes Applied

- Fixed `None`-input crashes when optional `prompt` or `document` JSON fields were omitted.
- Extracted shared controls into `backend/app/guardrails.py` to remove a circular import between `tasks.py` and `tools.py` and centralize redaction, retries, timeouts, token budgets, cost calculation, and output validation.
- Fixed `tools.py` so non-transient errors report the exact attempt count (`1 attempt(s)`), record failed DB rows, and emit redacted failure/timeout traces.
- Fixed `comparison` so total/partial vendor outages are never reported as fully successful live runs, and added `markdown_table`, `match_rate`, `difference_rate`, and `latency_delta_ms`.
- Added `backend/app/cli.py` so every task is runnable via a single documented terminal command without manual API crafting.
- Hardened artifact downloads against path traversal and updated `.dockerignore` (`**/.venv/`) to reduce Docker build context from ~40 MB to <70 KB.
- Fixed `sqlite:///:memory:` persistence in `backend/app/db.py` by reusing a single connection for in-memory URLs and added direct unit test suite `backend/tests/test_units.py` (bringing total tests from 35 to 58).

## Assessment reflection

This implementation isolates all provider-specific behavior behind a backend adapter (`providers.py`) and centralizes cross-cutting safety controls in `guardrails.py`, leaving the browser and CLI strictly responsible for configuration, inspection, and artifact export. Each Topic 14 task preserves the exact provider contract: Claude's top-level `system` parameter (never injected as a `system` role message), multi-turn `tool_use` blocks answered with matching `tool_result` IDs via an allow-listed `word_count` tool with strict JSON Schema validation, explicit branching on `end_turn`, `max_tokens`, and `tool_use`, a 100k-token long-context workflow reporting latency and configurable-rate USD cost from provider-reported token counts, and a ten-prompt Claude/OpenAI comparison generating both structured JSON metrics and a Markdown diff table.

Every run is persisted to SQLite with task, mode, status, inputs, outputs, provider call rows, and structured trace events (`provider_call`, `retry`, `timeout`, `budget_rejected`, `validation_rejected`, `validation_failed`, `tool_execution`, `tool_rejected`, `hop_limit`, and `stop_reason_branch`). Secrets are read solely from environment variables and stripped by a shared redaction helper before any error reaches logs, responses, or saved artifacts. Automated tests verify both success and failure paths for every task using isolated temporary databases and artifacts, plus a static scan confirming no API keys appear in source files.

Key engineering trade-offs and limitations remain transparent. Character-based token estimation is fast for early budget rejection but is not an exact tokenizer count; only provider-reported usage counts represent actual billing evidence. Model pricing changes over time, so rates are configurable via environment variables rather than treated as immutable constants. SQLite and in-process background tasks simplify local execution, whereas a multi-user production deployment would require PostgreSQL, authentication, restricted CORS, a durable worker queue, and live provider acceptance tests executed with server-side credentials. Offline demo runs and `backend/traces/*.json` are explicitly labeled simulated so they cannot be confused with live provider evidence. Publishing the public repository, attaching live-key outputs, and recording the demo video remain external submission steps.

## Demo and publication checklist

1. Configure provider keys in the server environment, then demonstrate a live SDK call, tool cycle, stop branch, long document usage/cost, and 10-prompt comparison.
2. Show automated test output (`58 passed`) and open at least three trace/artifact records.
3. State clearly which examples are simulated and which are live; never show a key.
4. Publish the repository and video only after reviewing and removing local/private data and confirming the public artifacts are safe.

See [`docs/`](./docs/README.md) for system design diagrams, codebase reference, implementation details, execution guide, testing results, and CI/CD documentation.
