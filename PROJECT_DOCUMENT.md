# Topic 14 — Implement Claude Models in Code: Complete Project Document

> **Repository:** [`pavan2002-veeraveni/claude-models-in-code`](https://github.com/pavan2002-veeraveni/claude-models-in-code) (`main`)
> **Live Deployment:** [`https://claude-models-in-code.vercel.app`](https://claude-models-in-code.vercel.app) (Vercel, FastAPI Fluid Compute, `dpl_DMrUcwk4WASoNWEHxCWdyGmSFAzk`, `READY`)
> **Assessment Date:** 2026-12-30
> **Head Commit Documented:** `5d97a0d`

This document describes the application **strictly as implemented and verified in the repository**. Planned, incomplete, assumed, simulated, or externally blocked items are explicitly labeled. No code, commands, test results, live provider metrics, screenshots, or traces have been fabricated.

---

## 1. Project Overview

### 1.1 Purpose, Users, and Main Features

**Topic 14 Assessment Lab (`Model Lab`)** is a local-first full-stack web workbench and single-command CLI built for the **Topic 14 — Implement Claude Models in Code** hands-on assessment. It targets assessors, technical reviewers, and developers evaluating Anthropic Claude integration alongside OpenAI comparison behavior.

Implemented features:
- **Five assessment tasks** accessible from the web UI, REST API, and CLI:
  1. **SDK setup (`sdk`):** Invokes Anthropic `messages.create` with a **top-level `system` parameter** (never a `role: "system"` message).
  2. **Tool use (`tools`):** Executes a bounded multi-turn loop handling `tool_use` blocks, strict allow-list/schema validation for `word_count`, and returning matching `tool_result` blocks in the next `user` turn.
  3. **Stop reasons (`stop`):** Explicitly branches on `end_turn`, `max_tokens`, and `tool_use` (plus quarantining unexpected values and empty `end_turn` text).
  4. **Long context (`long_context`):** Enforces a ≥ 100,000 estimated-token minimum and configurable upper token budget, returning provider-reported token usage, wall-clock latency, and configurable-rate USD cost.
  5. **Cross-vendor diff (`comparison`):** Sends the same 10 prompts (`PROMPTS`) to both Anthropic Claude and OpenAI, returning per-prompt rows, summary rates/latencies, and a Markdown comparison table.
- **Dual execution modes:**
  - `demo` — explicitly labeled **offline simulation** (`"status": "simulated"`). Never calls any provider API.
  - `live` — calls real Anthropic/OpenAI SDKs using backend environment variables only.
- **Persistence & observability:** SQLite tables (`runs`, `provider_calls`), structured JSON trace events, and downloadable JSON artifacts per run.
- **Packaging & automation:** Multi-stage non-root `Dockerfile`, single GitHub Actions CI/CD workflow (`.github/workflows/ci-cd.yml`) publishing multi-arch images to GHCR, and Vercel FastAPI deployment (`main.py`, `vercel.json`, `requirements.txt`).

### 1.2 How It Meets Assessment Goals

The assessment asks for runnable code implementing Claude message roles, top-level system prompts, tool-use loops, stop-reason branching, 100k-token long-context measurement, and a 10-prompt Claude vs. OpenAI diff, reinforced with six guardrails, automated tests, traces, and documentation. This repository implements the full software stack, CLI, API, UI, guardrails, unit/integration tests, Docker image, and CI/CD pipeline. Live provider outputs require user-supplied `ANTHROPIC_API_KEY` and `OPENAI_API_KEY` environment variables and are **not** executed or claimed as completed here.

### 1.3 Scope and Key Assumptions

| Item | Classification | Detail |
|---|---|---|
| Offline demo runs & sample traces | **Simulated** | Verify UI/API/artifact flows only; not evidence of live provider calls. |
| Token sizing | **Assumed heuristic** | Conservative character estimate `(len + 3) // 4`. Exact billing counts come only from provider-reported usage fields. |
| Cost calculation | **Configurable assumption** | Per-MTok rates default to `3.0` / `15.0` (Anthropic) and `0.40` / `1.60` (OpenAI) via environment variables because provider pricing changes. |
| Database engine | **Implemented / scoped** | SQLite only (`db.py` raises `RuntimeError` for non-SQLite URLs). PostgreSQL adapter is **planned/unimplemented**. |
| Authentication & CORS | **Out of local scope** | No auth; `allow_origins=["*"]`. Intended for local/demo use; hardening required before sensitive multi-user deployment. |
| Background execution | **Scoped** | In-process FastAPI `BackgroundTasks`; not durable across server restarts or serverless cold starts. |
| Vercel persistence | **Ephemeral** | Defaults to `/tmp/topic14.db` and `/tmp/artifacts` when `VERCEL` env var is set. Data is not durable across cold starts/instances. |
| Live provider calls | **Externally blocked** | `ANTHROPIC_API_KEY` and `OPENAI_API_KEY` are not configured in this workspace or Vercel deployment. |
| Stretch Task (Topic 1 integration) | **Externally blocked / not implemented** | Topic 1 agent loop source code is not present in this repository. |

---

## 2. Requirements and Acceptance Criteria

| Requirement / Criterion | Status | Implementation Location | Evidence |
|---|---|---|---|
| **Task 1 — SDK setup** (`messages.create` with top-level `system`) | Implemented & unit/integration tested; **live API run pending keys** | [`backend/app/providers.py`](backend/app/providers.py), [`backend/app/tasks.py`](backend/app/tasks.py) (`_live_sdk`), [`backend/app/cli.py`](backend/app/cli.py) | `test_sdk_live_uses_top_level_system_parameter`, `test_claude_text_concatenates_text_blocks_and_uses_top_level_system`, `test_sdk_live_quarantines_empty_output`, `test_live_mode_without_key_fails_clearly`; [`backend/traces/sdk-demo.json`](backend/traces/sdk-demo.json) (simulated) |
| **Task 2 — Tool use** (`tool_use` ↔ `tool_result` ID linkage) | Implemented & tested; **live API run pending keys** | [`backend/app/tools.py`](backend/app/tools.py) (`TOOLS`, `word_count`, `run_tool_agent`) | `test_tool_agent_full_cycle_links_tool_result_id`, `test_demo_tool_links_result_to_use_id`, `test_tool_agent_edge_branches`; [`backend/traces/tool-demo.json`](backend/traces/tool-demo.json) (simulated) |
| **Strict function schema** (`word_count`, `required`, `additionalProperties: false`, `maxLength`) | Implemented & tested | [`backend/app/tools.py`](backend/app/tools.py) (`TOOLS`, `word_count`) | `test_word_count_rejects_invalid_input`, `test_word_count_whitespace_edge_cases`, `test_tool_agent_rejects_unknown_tool_and_malformed_input` |
| **Dispatch loop & parallel (multiple) tool calls** | Implemented & tested (sequential loop over all blocks in one turn) | [`backend/app/tools.py`](backend/app/tools.py) (`for block in response.content`) | `test_tool_agent_full_cycle_links_tool_result_id`, `test_tool_agent_edge_branches` (2 `tool_use` blocks in one turn returning `tu_1` & `tu_2`) |
| **Recoverable vs. non-recoverable errors** | Partially implemented (transient API retries recover; invalid tool inputs/exceptions terminate & redact rather than feeding `is_error` back to model) | [`backend/app/tasks.py`](backend/app/tasks.py) (`_call`), [`backend/app/tools.py`](backend/app/tools.py), [`backend/app/main.py`](backend/app/main.py) | `test_call_retries_once_on_transient_timeout_then_succeeds`, `test_tool_agent_retries_transient_timeout_then_succeeds`, `test_tool_agent_non_transient_error_does_not_retry_and_records_failure` |
| **Task 3 — Stop reasons** (`end_turn`, `max_tokens`, `tool_use`) | Implemented & tested; **live API run pending keys** | [`backend/app/tasks.py`](backend/app/tasks.py) (`_live_stop`), [`backend/app/tools.py`](backend/app/tools.py) | `test_stop_reason_branches` (5 parametrized cases: `end_turn`, `max_tokens`, `tool_use`, `refusal`, blank `end_turn`); [`backend/traces/stop-reason-demo.json`](backend/traces/stop-reason-demo.json) (simulated) |
| **Task 4 — Long context** (100k-token doc, latency & cost) | Implemented & tested; **live 100k API run pending keys** | [`backend/app/tasks.py`](backend/app/tasks.py) (`_live_long_context`), [`backend/app/guardrails.py`](backend/app/guardrails.py) (`calculate_cost_usd`), [`backend/app/config.py`](backend/app/config.py) | `test_long_context_requires_real_100k_estimate_in_live_mode`, `test_long_context_rejects_over_token_budget`, `test_long_context_live_reports_usage_latency_and_cost`, `test_calculate_cost_usd_edge_cases` |
| **Task 5 — Cross-vendor diff** (same 10 prompts on Claude & OpenAI, tabulated) | Implemented & tested; **live 20-call run pending keys** | [`backend/app/tasks.py`](backend/app/tasks.py) (`PROMPTS`, `_live_comparison`, `_build_comparison_table`) | `test_prompt_set_is_exactly_ten`, `test_comparison_live_tabulates_all_ten_prompts`, `test_comparison_partial_and_total_failure`, CLI demo run |
| **Guardrail — Step limit** | Implemented & tested | [`backend/app/tools.py`](backend/app/tools.py) (`settings.max_hops`, default `5`) | `test_tool_agent_enforces_hop_limit_and_logs` |
| **Guardrail — Timeout** | Implemented & tested | [`backend/app/providers.py`](backend/app/providers.py) (`timeout=settings.call_timeout_seconds`, `max_retries=0`), [`backend/app/guardrails.py`](backend/app/guardrails.py) (`is_timeout_error`) | `test_anthropic_and_openai_clients_require_keys_and_set_timeout`, `test_call_retries_once_on_transient_timeout_then_succeeds`, `test_tool_agent_retries_transient_timeout_then_succeeds` |
| **Guardrail — Retry (exponential backoff, capped)** | Implemented & tested | [`backend/app/tasks.py`](backend/app/tasks.py) (`_call`), [`backend/app/tools.py`](backend/app/tools.py) (`0.15 * 2**attempt`, max 2 attempts) | `test_call_retries_once_on_transient_timeout_then_succeeds`, `test_call_stops_after_two_attempts_on_persistent_rate_limit` |
| **Guardrail — Token budget** | Implemented & tested | [`backend/app/guardrails.py`](backend/app/guardrails.py) (`enforce_token_budget`), [`backend/app/main.py`](backend/app/main.py) (`RunRequest` `max_length`) | `test_enforce_token_budget_pass_and_reject`, `test_sdk_rejects_over_budget_prompt`, `test_long_context_rejects_over_token_budget` |
| **Guardrail — Output validation & quarantine** | Implemented & tested | [`backend/app/guardrails.py`](backend/app/guardrails.py) (`validate_model_text`), [`backend/app/tasks.py`](backend/app/tasks.py), [`backend/app/tools.py`](backend/app/tools.py) | `test_validate_model_text_rejects_invalid`, `test_sdk_live_quarantines_empty_output`, `test_stop_reason_branches[end_turn-   -failed-complete-quarantined]`, `test_task_edge_cases_and_unknown_task` |
| **Guardrail — Secret hygiene** | Implemented & tested | [`backend/app/config.py`](backend/app/config.py), [`backend/app/guardrails.py`](backend/app/guardrails.py) (`redact_secrets`), [`.gitignore`](.gitignore) | `test_secret_redaction_strips_api_keys_and_bearer_tokens`, `test_no_hardcoded_api_keys_in_source_or_frontend`, scan `SCANNED_FILES=16 SECRET_HITS=0` |
| **Automated tests + pasted pytest output in README** | Complete | [`backend/tests/test_app.py`](backend/tests/test_app.py), [`backend/tests/test_units.py`](backend/tests/test_units.py), [`README.md`](README.md) | `59 passed, 1 warning in 4.40s` (verified locally & CI) |
| **Three structured JSON traces in `traces/`** | Complete (simulated only) | [`backend/traces/`](backend/traces/) (`sdk-demo.json`, `stop-reason-demo.json`, `tool-demo.json`) | Validated by GitHub Actions `backend-ci` job |
| **Pinned dependencies** | Complete | [`backend/requirements.txt`](backend/requirements.txt), [`requirements.txt`](requirements.txt) | Exact `==` pins for all direct packages |
| **README + 300-word reflection** | Complete | [`README.md`](README.md) | `302`-word reflection verified programmatically |
| **Stretch Task (Topic 1 integration)** | **Not implemented / externally blocked** | — | Topic 1 codebase not present in workspace |
| **Public GitHub repository** | **Complete** | [`pavan2002-veeraveni/claude-models-in-code`](https://github.com/pavan2002-veeraveni/claude-models-in-code) | Verified commits `9a2a139` through `5d97a0d` |
| **Loom / YouTube demo video** | **Pending (external)** | — | Must be recorded and submitted externally |
| **Optional PDF / DOCX documentation** | **Not created** | — | Optional deliverable; Markdown docs provided in [`docs/`](docs/README.md) |

---

## 3. Planning and Design

### 3.1 Implementation Plan & Actual Commit Progression

The repository history shows the incremental hardening progression:

1. **`9a2a139`** — Core Topic 14 workbench (`backend/app/`, `frontend/`), single-command CLI (`cli.py`), centralized `guardrails.py`, 35 integration tests (`test_app.py`), 3 sample traces, multi-stage `Dockerfile`, `.dockerignore`, single GitHub Actions workflow (`ci-cd.yml`), `README.md`, and `docs/`.
2. **`2e46994`** — Fixed invalid `aquasecurity/trivy-action@0.28.0` tag to `v0.36.0` after GitHub Actions run `52747211173` caught it.
3. **`144477b`** — Added 23 direct unit tests (`test_units.py`, 58 total) and fixed `sqlite:///:memory:` connection reuse in `db.py`.
4. **`715145c`** — Added Vercel FastAPI entrypoint (`main.py`), `vercel.json`, root `requirements.txt`, and `/tmp` writable defaults when `VERCEL` is set.
5. **`373cddc`** — Inlined pinned runtime dependencies directly into root `requirements.txt` after Vercel's parser rejected `-r backend/requirements.txt`.
6. **`9c26a50`** — Fixed file-based SQLite connection closing leak (`@contextmanager`), hardened numeric env-var parsing (`_env_int`/`_env_float`), disabled Export JSON while runs are `running`, hardened non-JSON API error handling, added status pill colors, escaped `data-id`, and fixed single-column `.form-grid` (59 tests total).
7. **`5d97a0d`** — Increased frontend typography scale and container spacing for desktop web readability (`frontend/styles.css`).

### 3.2 Key Design Decisions & Alternatives Evidenced

- **Provider adapter isolation (`providers.py`):** Keeps `anthropic` and `openai` imports lazy and isolated so offline tests, demo mode, and FastAPI startup succeed even without keys. SDK-internal retries are disabled (`max_retries=0`) so retry count, exponential delay, and trace logging stay deterministically under orchestrator control.
- **Centralized guardrails (`guardrails.py`):** Eliminated a circular import between `tasks.py` and `tools.py` and ensured uniform token budgets, redaction, validation, timeout/transient classification, and cost calculation.
- **Configurable pricing instead of hardcoded constants:** README and `config.py` document that model prices change over time; defaults are exposed through `ANTHROPIC_INPUT_COST_PER_MTOK`, `ANTHROPIC_OUTPUT_COST_PER_MTOK`, `OPENAI_INPUT_COST_PER_MTOK`, and `OPENAI_OUTPUT_COST_PER_MTOK`. Cost stays `null` when provider usage is absent or in demo mode.
- **SQLite with isolated data-access layer (`db.py`):** Avoids external database setup locally while keeping all SQL in one module so PostgreSQL can replace it later (not yet implemented).
- **Root `main.py` for Vercel instead of `app.py`:** Prevents Python module shadowing with the `backend/app/` package.
- **Inlined root `requirements.txt` instead of `-r backend/requirements.txt`:** Required by Vercel's Python requirements parser (`PYTHON_REQUIREMENTS_PARSE_ERROR`).
- **Vanilla HTML/CSS/JS frontend:** Zero Node build step or `node_modules` dependency; served directly by FastAPI `StaticFiles` (and promoted to CDN on Vercel).

### 3.3 System Architecture Diagram

```mermaid
flowchart LR
    UI["Browser UI\nfrontend/index.html + app.js + styles.css"] -->|REST JSON| API["FastAPI\nbackend/app/main.py"]
    CLI["CLI Runner\nbackend/app/cli.py"] --> EXEC["Task Orchestrator\nbackend/app/tasks.py"]
    VENTRY["Vercel Entrypoint\nmain.py"] --> API
    API --> VAL["Pydantic Validation\nRunRequest"]
    VAL --> EXEC
    EXEC --> GR["Guardrails\nbackend/app/guardrails.py"]
    EXEC -->|mode=demo| SIM["Offline Simulation\nstatus=simulated"]
    EXEC -->|mode=live| TOOLS["Tool Loop\nbackend/app/tools.py"]
    EXEC -->|mode=live| PROV["Provider Adapters\nbackend/app/providers.py"]
    TOOLS --> PROV
    PROV --> CLAUDE["Anthropic SDK\nmessages.create"]
    PROV --> OPENAI["OpenAI SDK\nresponses.create"]
    EXEC --> DB["SQLite Repository\nbackend/app/db.py"]
    API --> ART["JSON Artifacts\nartifacts/<run_id>.json"]
    CLI --> ART
```

### 3.4 Execution Workflow Diagram

```mermaid
flowchart TD
    A["User input (UI or CLI)"] --> B["Validate task, mode, and max_length"]
    B -->|Invalid| C["HTTP 422 / CLI exit 2"]
    B -->|Valid| D["Insert runs row (status=running)"]
    D --> E{"mode?"}
    E -->|demo| F["Emit mode=simulated trace\nReturn preview payload"]
    E -->|live| G["Enforce token budget\n(budget_rejected on overflow)"]
    G --> H["Provider call (timeout, max_retries=0)"]
    H -->|Transient error, attempt 1| I["Log timeout/retry\nSleep 0.15s, retry once"]
    I --> H
    H -->|Failure| J["Log failed provider_call\nRedact error, persist"]
    H -->|stop_reason=tool_use| K["Allow-list + schema check\nExecute word_count"]
    K -->|hop < max_hops| H
    K -->|hop limit hit| L["Log hop_limit\nstatus=incomplete"]
    H -->|end_turn / max_tokens / other| M["validate_model_text()\nQuarantine if empty/unknown"]
    F --> N["Update runs table + write JSON artifact"]
    J --> N
    L --> N
    M --> N
    N --> O["UI polls GET /api/runs/{id} & enables Export JSON"]
```

---

## 4. Application Architecture

### 4.1 Module & File Inventory (Real Repository Paths)

| Layer | Path | Responsibility |
|---|---|---|
| Root Vercel entrypoint | [`main.py`](main.py) | Adds `backend/` to `sys.path` and re-exports FastAPI `app`. |
| Vercel config | [`vercel.json`](vercel.json) | `framework: "fastapi"`, `maxDuration: 300`, excludes tests/docs/artifacts/data. |
| Root runtime deps | [`requirements.txt`](requirements.txt) | Inlined pinned runtime packages (without `pytest`) for Vercel builds. |
| Backend deps | [`backend/requirements.txt`](backend/requirements.txt) | Exact pinned packages including `pytest==8.3.5`. |
| Configuration | [`backend/app/config.py`](backend/app/config.py) | Immutable `Settings` dataclass, `_env_int` / `_env_float` parsers, Vercel `/tmp` defaults. |
| Database | [`backend/app/db.py`](backend/app/db.py) | Context-managed SQLite connections, `:memory:` reuse, schema creation, CRUD helpers. |
| Guardrails | [`backend/app/guardrails.py`](backend/app/guardrails.py) | `redact_secrets`, `make_trace`, `estimate_tokens`, `enforce_token_budget`, `validate_model_text`, `is_transient_error`, `is_timeout_error`, `calculate_cost_usd`. |
| Providers | [`backend/app/providers.py`](backend/app/providers.py) | Lazy Anthropic (`messages.create`) and OpenAI (`responses.create`) adapters with timeouts and `max_retries=0`. |
| Task orchestrator | [`backend/app/tasks.py`](backend/app/tasks.py) | `TASKS`, `PROMPTS` (10 items), `_call()`, `_demo_task()`, `_build_comparison_table()`, and `_live_sdk` / `_live_tools` / `_live_stop` / `_live_long_context` / `_live_comparison`. |
| Tool dispatcher | [`backend/app/tools.py`](backend/app/tools.py) | `TOOLS` JSON Schema, `word_count()`, and bounded `run_tool_agent()`. |
| API server | [`backend/app/main.py`](backend/app/main.py) | FastAPI app, `lifespan`, CORS, `RunRequest`, REST endpoints, `perform_run()`, path-traversal guard, static frontend mount. |
| CLI runner | [`backend/app/cli.py`](backend/app/cli.py) | Single-command runner (`python -m app.cli`) reusing the exact orchestration and persistence layer. |
| Local entrypoint | [`backend/app/__main__.py`](backend/app/__main__.py) | Runs `uvicorn` with `reload=True` on `127.0.0.1:8000`. |
| Frontend | [`frontend/index.html`](frontend/index.html), [`frontend/app.js`](frontend/app.js), [`frontend/styles.css`](frontend/styles.css) | Single-page workbench with escaped DOM rendering, polling, trace list, history, artifact download, and desktop typography scale. |
| Tests | [`backend/tests/test_app.py`](backend/tests/test_app.py), [`backend/tests/test_units.py`](backend/tests/test_units.py) | 35 integration tests + 24 unit tests = **59 tests**. |
| Sample traces | [`backend/traces/sdk-demo.json`](backend/traces/sdk-demo.json), [`stop-reason-demo.json`](backend/traces/stop-reason-demo.json), [`tool-demo.json`](backend/traces/tool-demo.json) | Explicitly simulated reference JSON traces. |
| Containerization | [`Dockerfile`](Dockerfile), [`.dockerignore`](.dockerignore) | Two-stage `python:3.12-slim`, non-root `appuser` (UID `10001`), stdlib `HEALTHCHECK`, excludes `**/.venv/`. |
| CI/CD | [`.github/workflows/ci-cd.yml`](.github/workflows/ci-cd.yml) | Single workflow: `backend-ci`, `frontend-ci`, `docker-ci` (smoke test + Trivy `v0.36.0`), `publish` (multi-arch GHCR). |
| Supplemental docs | [`docs/README.md`](docs/README.md) (+ 6 focused docs) | Index, system design, codebase, implementation, execution, testing, deployment/CI/CD. |

### 4.2 Request & Data Flow

1. User clicks **Run selected task** in `frontend/app.js` (or runs `python -m app.cli`).
2. FastAPI validates `RunRequest` (`task`, `mode`, `prompt <= 20,000`, `document <= 1,000,000`).
3. `db.create_run()` inserts a `running` row into `runs`.
4. For `mode="demo"`, `perform_run()` runs synchronously; for `mode="live"`, FastAPI schedules `perform_run()` via `BackgroundTasks` and returns immediately so the UI polls `GET /api/runs/{id}`.
5. `tasks.execute()` routes to `_demo_task()` or the matching `_live_*()` handler, recording provider calls in `provider_calls` and appending structured events to `traces`.
6. `perform_run()` maps task result statuses (`failed`/`quarantined` → `failed`, `incomplete` → `incomplete`, else `completed`), persists `result_json` and redacted `error`, and writes `<artifact_dir>/<run_id>.json`.
7. The UI renders the status pill, formatted JSON, trace event rows, refreshed run history, and enables **Export JSON**.

### 4.3 Logging & Error Handling

- No external logging/APM framework (e.g., Sentry, OpenTelemetry) is integrated. Observability consists of structured in-memory trace arrays persisted inside `runs.result_json` and JSON artifacts, plus `provider_calls` SQLite rows and standard Uvicorn stdout/stderr logs.
- All caught error strings in `main.py`, `tasks.py`, `tools.py`, and `cli.py` pass through `redact_secrets()` and are truncated to 500 characters; Python tracebacks are **never** returned to the caller.

---

## 5. Data Model and API

### 5.1 SQLite Schema & Migrations

- **Migrations:** There is **no migration tool** (no Alembic/Flyway). `db.init_db()` runs idempotent `CREATE TABLE IF NOT EXISTS` and `CREATE INDEX IF NOT EXISTS` statements on FastAPI `lifespan` startup and CLI invocation.

| Table | Column | Type / Constraint | Notes |
|---|---|---|---|
| `runs` | `id` | `TEXT PRIMARY KEY` | UUID4 string |
| `runs` | `task` | `TEXT NOT NULL` | `sdk`, `tools`, `stop`, `long_context`, or `comparison` |
| `runs` | `mode` | `TEXT NOT NULL` | `demo` or `live` |
| `runs` | `status` | `TEXT NOT NULL` | `running`, `completed`, `incomplete`, or `failed` |
| `runs` | `input_json` | `TEXT NOT NULL` | Serialized request payload (`prompt`, `document`) |
| `runs` | `result_json` | `TEXT` (nullable) | Serialized task result including `traces` |
| `runs` | `error` | `TEXT` (nullable) | Redacted error message (max 500 chars) |
| `runs` | `created_at` | `TEXT NOT NULL` | UTC ISO-8601 timestamp |
| `runs` | `completed_at` | `TEXT` (nullable) | UTC ISO-8601 timestamp |
| `provider_calls` | `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | Row ID |
| `provider_calls` | `run_id` | `TEXT NOT NULL` | FK → `runs(id)` |
| `provider_calls` | `provider` | `TEXT NOT NULL` | `anthropic` or `openai` |
| `provider_calls` | `model` | `TEXT NOT NULL` | Model ID |
| `provider_calls` | `latency_ms` | `INTEGER NOT NULL` | Wall-clock latency in ms |
| `provider_calls` | `input_tokens` | `INTEGER` (nullable) | Provider-reported input tokens |
| `provider_calls` | `output_tokens` | `INTEGER` (nullable) | Provider-reported output tokens |
| `provider_calls` | `stop_reason` | `TEXT` (nullable) | Provider stop reason / status |
| `provider_calls` | `outcome` | `TEXT NOT NULL` | `success` or `failed` |

Indexes: `idx_runs_created ON runs(created_at DESC)`, `idx_calls_run ON provider_calls(run_id)`.

### 5.2 Implemented REST Endpoints

| Method | Route | Purpose | Request Shape | Response Shape | Error Responses |
|---|---|---|---|---|---|
| `GET` | `/api/health` | Service liveness check | — | `{"status":"ok","service":"topic14-assessment-lab"}` | — |
| `GET` | `/api/tasks` | List 5 tasks & key presence flags | — | `{"tasks":[...],"providers":{"anthropic_configured":bool,"openai_configured":bool}}` | — |
| `GET` | `/api/runs` | List latest 50 saved runs | — | `{"runs":[{id,task,mode,status,created_at,completed_at,error},...]}` | — |
| `GET` | `/api/runs/{run_id}` | Fetch run detail + `provider_calls` | — | Run record with parsed `input`, `result`, `provider_calls` | `404 Run not found` |
| `POST` | `/api/runs` | Execute a demo or live run | `{"task":str,"mode":"demo"|"live","prompt"?:str<=20000,"document"?:str<=1000000}` | `{"run":{...}}` | `422` unknown task / invalid mode / length overflow; `400` demo exception |
| `GET` | `/api/runs/{run_id}/artifact` | Download saved JSON artifact | — | File (`application/json`, `topic14-{run_id}.json`) | `404 Artifact not found` (including path-traversal attempts) |
| `GET` | `/` | Serve static web UI | — | `frontend/index.html`, `/styles.css`, `/app.js` | `404` unknown static asset |

---

## 6. Function Calling Implementation

### 6.1 Tool Definition & JSON Schema

Implemented in [`backend/app/tools.py`](backend/app/tools.py):

```python
TOOLS = [{
    "name": "word_count",
    "description": "Count whitespace-separated words in text.",
    "input_schema": {
        "type": "object",
        "properties": {"text": {"type": "string", "maxLength": 20000}},
        "required": ["text"],
        "additionalProperties": False,
    },
}]
```

- **Required fields:** `["text"]` (no enums used).
- **Implementation:** `word_count(text: str) -> str` validates `isinstance(text, str)` and `len(text) <= 20000`, returning `str(len(text.split()))`.
- **Result format sent back to Claude:** `{"type": "tool_result", "tool_use_id": block.id, "content": content}`.

### 6.2 Conversation Turn Handling & Multi-Call Dispatch

1. Initial user turn: `messages = [{"role": "user", "content": prompt}]`.
2. Each hop calls `client.messages.create(..., system=..., tools=TOOLS, messages=messages)` and appends `{"role": "assistant", "content": response.content}`.
3. When `response.stop_reason == "tool_use"`, **every** `tool_use` block in `response.content` is iterated sequentially, validated, executed, collected into `results`, and appended in **one** next turn: `{"role": "user", "content": results}` with matching `tool_use_id` values.

### 6.3 Error Handling & Unsafe Dispatch Prevention

| Failure Scenario | Actual Behavior in Code |
|---|---|
| Unknown tool name | Allow-list check `block.name != "word_count"` logs `tool_rejected` and raises `ValueError`. No dynamic `eval`, `getattr`, or registry lookup is used. |
| Malformed / extra / missing arguments | Checks `isinstance(block.input, dict) and set(block.input) == {"text"}`; logs `tool_rejected` and raises `ValueError`. |
| Non-string or >20,000-char `text` | `word_count()` raises `ValueError`. |
| `stop_reason == "tool_use"` with zero `tool_use` blocks | Raises `ValueError("tool_use stop reason contained no tool_use blocks.")` instead of sending an empty user message. |
| Exception raised inside a tool | Propagates out of `run_tool_agent()` to `perform_run()` / `run_cli()`, where `redact_secrets()` strips keys, truncates to 500 chars, persists `status="failed"`, and prevents raw traceback leakage. *(Note: the tool loop does **not** catch tool exceptions to feed `is_error: true` back to Claude for self-correction.)* |

---

## 7. Reliability, Security, and Observability

### 7.1 Guardrails Matrix

| Control | Implementation | Status |
|---|---|---|
| **Step / hop limit** | `settings.max_hops` (default `5`) caps `run_tool_agent()`; logs `hop_limit` and returns `status="incomplete"`. | Complete |
| **Per-call timeout** | `timeout=settings.call_timeout_seconds` (default `20.0`) passed to both Anthropic and OpenAI SDK clients (`max_retries=0`); logs `timeout` trace on `APITimeoutError` / `TimeoutError` / `ReadTimeout`. | Complete |
| **Retry / exponential backoff** | At most 1 retry (2 total attempts) on `APIConnectionError`, `APITimeoutError`, `RateLimitError`, `InternalServerError`; delay `0.15 * (2 ** attempt)` seconds; logs `retry`. Non-transient errors fail after 1 attempt. | Complete |
| **Input token budget** | `enforce_token_budget()` caps `sdk`/`stop` at `min(5000, max_input_tokens)` and `tools`/`long_context` at `max_input_tokens` (`120000` default). Pydantic also caps `prompt <= 20000` chars and `document <= 1000000` chars. | Complete |
| **Output token budget** | `max_tokens=512` (Anthropic) / `max_output_tokens=512` (OpenAI) hardcoded in `providers.py` and `tools.py`. | Partial (not env-configurable) |
| **Final-output validation** | `validate_model_text()` quarantines non-string or blank/whitespace output (`status="quarantined"`, `validation_failed` trace). | Complete |
| **Secret handling & redaction** | Keys read only from environment variables (`config.py`); `redact_secrets()` masks `sk-ant-*`, `sk-*` (12+ chars), and `Bearer *` tokens across `main.py`, `tasks.py`, `tools.py`, and `cli.py`. | Complete |
| **Path-traversal guard** | `artifact()` checks `path.resolve().is_relative_to(artifact_root)` in addition to DB ID lookup. | Complete |
| **Authentication / rate limiting / strict CORS** | No auth, no rate limiter, `allow_origins=["*"]`. | Missing (local-scaffold scope) |
| **Exact tokenizer counting** | Uses character heuristic `(len + 3) // 4`; no `tiktoken` or Anthropic token-counting endpoint call. | Partial |
| **Durable background jobs** | Uses in-process FastAPI `BackgroundTasks`. | Missing (not restart-durable) |

### 7.2 Structured Trace Fields & Examples

Every trace event contains `timestamp`, `run_id`, `task`, and `event`, plus event-specific metadata (`provider`, `model`, `latency_ms`, `input_tokens`, `output_tokens`, `stop_reason`, `outcome`, `attempts`, `delay_seconds`, `reason`, `estimated_tokens`, `budget`, `tool_use_id`, `name`, `validated`, `result`, `max_hops`, `branch`).

Sanitized sample trace files committed in the repository (**all explicitly simulated**):
- [`backend/traces/sdk-demo.json`](backend/traces/sdk-demo.json)
- [`backend/traces/stop-reason-demo.json`](backend/traces/stop-reason-demo.json)
- [`backend/traces/tool-demo.json`](backend/traces/tool-demo.json)

---

## 8. Frontend Experience

Implemented across [`frontend/index.html`](frontend/index.html), [`frontend/app.js`](frontend/app.js), and [`frontend/styles.css`](frontend/styles.css):
- **Layout:** Fixed left sidebar (`256px`), header with live provider-key chip, 3 KPI cards (task count `05`, configured keys `X / 2`, recent run count), 5 clickable task cards, single-column run configuration panel (toggling `prompt` vs. `document` with live character-based token estimate), split Result / Trace Events cards, Recent Runs history list, dark Architecture flow card, and footer.
- **Loading / empty / error states:** Disables **Run selected task** (`Running…`) and **Export JSON** while `status === "running"`, polls `/api/runs/{id}` every 1s up to 240 times, shows dedicated empty states, displays colored status pills (`pill`, `pill-failed`, `pill-warn`, `pill-simulated`), parses non-JSON HTTP errors safely, escapes HTML/attributes with `esc()`, and surfaces history-fetch errors.
- **Typography:** Updated in commit `5d97a0d` to desktop-readable scale (`15px` body, `36px` `h1`, `22px` `h2`, `16px` lead, `13.5px` card descriptions, `13px` JSON/trace mono).
- **Screenshots:** **No screenshots are stored in the repository.** *(A browser screenshot was inspected during the session to verify the small-font issue, which led to commit `5d97a0d`, but is not committed to git.)*

---

## 9. Setup and Execution

### 9.1 Prerequisites & Environment Variables

- **Prerequisites:** Python `3.10+` (tested locally on `3.13.15`; Docker image & GitHub Actions use `3.12`), optional Docker Desktop, optional Anthropic/OpenAI API keys for live mode.
- **Environment variables (names only; no secrets committed; `.env` is not auto-loaded):**
  - `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`
  - `ANTHROPIC_MODEL` (default `claude-sonnet-4-20250514`), `OPENAI_MODEL` (default `gpt-4.1-mini`)
  - `DATABASE_URL` (default `sqlite:///./data/topic14.db`; `sqlite:////tmp/topic14.db` when `VERCEL` is set)
  - `ARTIFACT_DIR` (default `artifacts`; `/tmp/artifacts` when `VERCEL` is set)
  - `MAX_HOPS` (`5`), `CALL_TIMEOUT_SECONDS` (`20.0`), `MAX_INPUT_TOKENS` (`120000`)
  - `ANTHROPIC_INPUT_COST_PER_MTOK` (`3.0`), `ANTHROPIC_OUTPUT_COST_PER_MTOK` (`15.0`), `OPENAI_INPUT_COST_PER_MTOK` (`0.40`), `OPENAI_OUTPUT_COST_PER_MTOK` (`1.60`)

### 9.2 Exact Supported Commands

```powershell
# 1. Install dependencies (PowerShell)
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. Database initialization
# Automatic via db.init_db() on server startup or CLI run (no manual migration command).

# 3. Start backend + static frontend locally
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 4. Run each task via single-command CLI (demo mode — mocked/offline, no API keys)
.\.venv\Scripts\python.exe -m app.cli --task sdk --mode demo
.\.venv\Scripts\python.exe -m app.cli --task tools --mode demo --prompt "Count the words: reliable agents validate tool inputs."
.\.venv\Scripts\python.exe -m app.cli --task stop --mode demo
.\.venv\Scripts\python.exe -m app.cli --task long_context --mode demo --document-file path\to\document.txt
.\.venv\Scripts\python.exe -m app.cli --task comparison --mode demo --output ..\artifacts\comparison-demo.json

# 5. Run against real providers (requires keys in process environment)
$env:ANTHROPIC_API_KEY = "your-key-here"
$env:OPENAI_API_KEY    = "your-key-here"
.\.venv\Scripts\python.exe -m app.cli --task sdk --mode live

# 6. Run automated tests
.\.venv\Scripts\python.exe -m compileall -q app tests
.\.venv\Scripts\python.exe -m pytest -v

# 7. Docker build & run (from repo root)
docker build -t topic14-assessment-lab:local .
docker run --rm -p 8000:8000 topic14-assessment-lab:local
```

Observed CLI output excerpt (run earlier against temp SQLite file for `comparison --mode demo`): exited `0` (`CLI_EXIT=0`), returned JSON with `"status": "simulated"`, 10 prompt entries, `"unavailable_count": 10`, `"match_rate": null`, `"markdown_table"`, and a `"mode"` trace with `"notice": "No provider API was called."`.

---

## 10. Testing and Verification

### 10.1 Automated Test Suites

- **[`backend/tests/test_app.py`](backend/tests/test_app.py) (35 integration tests):** Isolated `tmp_path` SQLite DB and artifact dir; covers API contract, root HTML serving, `422` validation, path traversal `404`, `null` input defaults, live mocked SDK top-level `system` + empty quarantine + missing key + budget rejection, demo & live tool-use cycle + unknown/extra-key/empty-block rejection + hop limit + non-transient single-attempt error + transient timeout retry, all 5 stop-reason branches, long-context `<100k` / over-budget / live usage+cost, 10-prompt comparison (full, partial, total failure), all 5 offline previews, `_call()` timeout retry & 2-attempt rate-limit cap, secret redaction, repository secret scan, and CLI execution/error exit code.
- **[`backend/tests/test_units.py`](backend/tests/test_units.py) (24 unit tests):** Direct unit coverage for `guardrails.py` (`estimate_tokens`, `enforce_token_budget`, `validate_model_text`, error classification, 500-char redacted truncation, `calculate_cost_usd`), `providers.py` (missing-key errors, `timeout` + `max_retries=0`, multi-block `claude_text`, `openai_text` missing `usage`/`status`), `db.py` (CRUD, non-SQLite error, `:memory:` persistence), `config.py` (`_env_int`/`_env_float`), `word_count` whitespace edge cases, multi-tool-call turn + `max_tokens`/`refusal`/empty `end_turn` in `run_tool_agent`, unknown task / stop-fail / long-context missing-usage & failure branches, `GET /api/runs`, and CLI live failure exit code `1` with redaction.

### 10.2 Actual Automated Test Output

Command: `.\.venv\Scripts\python.exe -m pytest -v` (from `backend/`):

```text
============================= test session starts =============================
platform win32 -- Python 3.13.15, pytest-8.3.5, pluggy-1.7.0
rootdir: C:\Users\chinn\Downloads\topic14-assessment-lab\topic14-assessment-lab\backend
plugins: anyio-4.17.0
collected 59 items

tests/test_app.py::test_health_and_tasks PASSED                          [  1%]
tests/test_app.py::test_frontend_served_at_root PASSED                   [  3%]
tests/test_app.py::test_unknown_task_rejected PASSED                     [  5%]
tests/test_app.py::test_invalid_mode_rejected PASSED                     [  6%]
tests/test_app.py::test_artifact_download_and_path_traversal_blocked PASSED [  8%]
tests/test_app.py::test_missing_optional_prompt_and_document_do_not_crash PASSED [ 10%]
tests/test_app.py::test_sdk_live_uses_top_level_system_parameter PASSED  [ 11%]
tests/test_app.py::test_sdk_live_quarantines_empty_output PASSED         [ 13%]
tests/test_app.py::test_live_mode_without_key_fails_clearly PASSED       [ 15%]
tests/test_app.py::test_sdk_rejects_over_budget_prompt PASSED            [ 16%]
tests/test_app.py::test_demo_tool_links_result_to_use_id PASSED          [ 18%]
tests/test_app.py::test_word_count_rejects_invalid_input PASSED          [ 20%]
tests/test_app.py::test_tool_agent_full_cycle_links_tool_result_id PASSED [ 22%]
tests/test_app.py::test_tool_agent_rejects_unknown_tool_and_malformed_input PASSED [ 23%]
tests/test_app.py::test_tool_agent_enforces_hop_limit_and_logs PASSED    [ 25%]
tests/test_app.py::test_tool_agent_non_transient_error_does_not_retry_and_records_failure PASSED [ 27%]
tests/test_app.py::test_tool_agent_retries_transient_timeout_then_succeeds PASSED [ 28%]
tests/test_app.py::test_stop_reason_branches[end_turn-complete answer-completed-complete-passed] PASSED [ 30%]
tests/test_app.py::test_stop_reason_branches[max_tokens-partial ans-incomplete-incomplete-truncated] PASSED [ 32%]
tests/test_app.py::test_stop_reason_branches[tool_use--completed-continue_tool_cycle-action_required] PASSED [ 33%]
tests/test_app.py::test_stop_reason_branches[refusal--failed-unknown-quarantined] PASSED [ 35%]
tests/test_app.py::test_stop_reason_branches[end_turn-   -failed-complete-quarantined] PASSED [ 37%]
tests/test_app.py::test_long_context_requires_real_100k_estimate_in_live_mode PASSED [ 38%]
tests/test_app.py::test_long_context_rejects_over_token_budget PASSED    [ 40%]
tests/test_app.py::test_long_context_live_reports_usage_latency_and_cost PASSED [ 42%]
tests/test_app.py::test_prompt_set_is_exactly_ten PASSED                 [ 44%]
tests/test_app.py::test_comparison_live_tabulates_all_ten_prompts PASSED [ 45%]
tests/test_app.py::test_comparison_partial_and_total_failure PASSED      [ 47%]
tests/test_app.py::test_each_assessment_task_has_offline_success_preview PASSED [ 49%]
tests/test_app.py::test_call_retries_once_on_transient_timeout_then_succeeds PASSED [ 50%]
tests/test_app.py::test_call_stops_after_two_attempts_on_persistent_rate_limit PASSED [ 52%]
tests/test_app.py::test_secret_redaction_strips_api_keys_and_bearer_tokens PASSED [ 54%]
tests/test_app.py::test_no_hardcoded_api_keys_in_source_or_frontend PASSED [ 55%]
tests/test_app.py::test_cli_runs_demo_task_and_writes_artifact PASSED    [ 57%]
tests/test_app.py::test_cli_missing_document_file_returns_error PASSED   [ 59%]
tests/test_units.py::test_estimate_tokens[empty] PASSED                  [ 61%]
tests/test_units.py::test_estimate_tokens[single] PASSED                 [ 62%]
tests/test_units.py::test_estimate_tokens[exact-four] PASSED             [ 64%]
tests/test_units.py::test_estimate_tokens[five-chars] PASSED             [ 66%]
tests/test_units.py::test_estimate_tokens[100k-doc] PASSED               [ 67%]
tests/test_units.py::test_enforce_token_budget_pass_and_reject PASSED    [ 69%]
tests/test_units.py::test_validate_model_text_rejects_invalid[None] PASSED [ 71%]
tests/test_units.py::test_validate_model_text_rejects_invalid[123] PASSED [ 72%]
tests/test_units.py::test_validate_model_text_rejects_invalid[] PASSED   [ 74%]
tests/test_units.py::test_validate_model_text_rejects_invalid[   \n\t  ] PASSED [ 76%]
tests/test_units.py::test_validate_model_text_rejects_invalid[bad_value4] PASSED [ 77%]
tests/test_units.py::test_validate_model_text_accepts_non_empty PASSED   [ 79%]
tests/test_units.py::test_error_classification_and_redaction_truncation PASSED [ 81%]
tests/test_units.py::test_calculate_cost_usd_edge_cases PASSED           [ 83%]
tests/test_units.py::test_anthropic_and_openai_clients_require_keys_and_set_timeout PASSED [ 84%]
tests/test_units.py::test_claude_text_concatenates_text_blocks_and_uses_top_level_system PASSED [ 86%]
tests/test_units.py::test_openai_text_handles_usage_and_missing_status PASSED [ 88%]
tests/test_units.py::test_db_crud_and_rejects_non_sqlite PASSED          [ 89%]
tests/test_units.py::test_db_supports_in_memory_sqlite PASSED            [ 91%]
tests/test_units.py::test_config_env_parsers_handle_empty_and_invalid PASSED [ 93%]
tests/test_units.py::test_word_count_whitespace_edge_cases PASSED        [ 94%]
tests/test_units.py::test_tool_agent_edge_branches PASSED                [ 96%]
tests/test_units.py::test_task_edge_cases_and_unknown_task PASSED        [ 98%]
tests/test_units.py::test_list_runs_endpoint_and_cli_live_failure_exit_code PASSED [100%]

============================== warnings summary ===============================
.venv\Lib\site-packages\starlette\testclient.py:37
  C:\Users\chinn\Downloads\topic14-assessment-lab\topic14-assessment-lab\backend\.venv\Lib\site-packages\starlette\testclient.py:37: DeprecationWarning: The anyio.abc.BlockingPortal alias is deprecated, use anyio.from_thread.BlockingPortal instead.
    _PortalFactoryType = typing.Callable[[], typing.ContextManager[anyio.abc.BlockingPortal]]

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
======================== 59 passed, 1 warning in 4.40s ========================
```

### 10.3 Automated vs. Manual / External Verification

- **Automated (verified):** `pytest -v` (`59 passed, 1 warning`), `node --check frontend/app.js`, `python -m compileall -q app tests`, secret regex scan (`SCANNED_FILES=16 SECRET_HITS=0`), GitHub Actions runs `52749173049`, `52750546248`, `52753156123`, `52753751485` (all `completed`/`success`; run `52754251128` for `5d97a0d` was `queued` when inspected).
- **Manual / scripted smoke checks (verified):** Local Docker container build & smoke test (`CONTAINER_UID=10001`, `DOCKER_SMOKE_PASSED`), CLI `comparison --mode demo` (`CLI_EXIT=0`), live Vercel probes (`/`, `/app.js`, `/styles.css`, `/api/health`, `/api/tasks`, `POST /api/runs`, `/api/runs/{id}/artifact` → `LIVE_VERCEL_SMOKE_OK`, `LIVE_CSS_UPDATED_OK len=10530`, `0` error/fatal runtime logs).
- **Not run (externally blocked):** Live Anthropic Claude / OpenAI API calls (no keys configured), browser screenshot visual regression suite, load/performance testing.

---

## 11. Results and Evidence

### 11.1 Collected Measurements

| Metric | Value | Source |
|---|---|---|
| Automated tests passing | `59 / 59` (`1` upstream Starlette/anyio warning) | Local `pytest -v` (`4.40s`) |
| Hardcoded API key hits | `0` across `16` scanned files | Regex scan on `backend/app/`, `backend/traces/`, `frontend/` |
| Docker container user | UID `10001` (non-root) | `docker exec topic14-smoke id -u` |
| Incremental Docker build context | `68.88 kB` (down from `40.01 MB` before `**/.venv/` fix) | Docker Buildx output |
| GitHub Actions CI/CD (`9c26a50`) | `success` (run `52753751485`; prior runs also passed) | `gh run list` |
| Vercel production deploy (`5d97a0d`) | `READY` (`dpl_DMrUcwk4WASoNWEHxCWdyGmSFAzk`) | Vercel MCP `list_deployments` |
| Vercel runtime `error`/`fatal` logs | `0` logged errors | Vercel MCP `get_runtime_logs` |
| Live provider latency, token counts, retry rate, failure rate, USD cost | **Not collected** | Requires real `ANTHROPIC_API_KEY` and `OPENAI_API_KEY` |

### 11.2 Evidence Links

- **Source & tests:** [`backend/app/`](backend/app/), [`backend/tests/test_app.py`](backend/tests/test_app.py), [`backend/tests/test_units.py`](backend/tests/test_units.py)
- **Simulated JSON traces:** [`backend/traces/`](backend/traces/)
- **CI/CD runs:** [Run `52753751485` (`9c26a50`, success)](https://github.com/pavan2002-veeraveni/claude-models-in-code/actions/runs/52753751485), [Run `52754251128` (`5d97a0d`, queued)](https://github.com/pavan2002-veeraveni/claude-models-in-code/actions/runs/52754251128)
- **Live Vercel app:** [`https://claude-models-in-code.vercel.app`](https://claude-models-in-code.vercel.app) (inspector: [`DMrUcwk4WASoNWEHxCWdyGmSFAzk`](https://vercel.com/pavanresonira-6509s-projects/claude-models-in-code/DMrUcwk4WASoNWEHxCWdyGmSFAzk))
- **Local gitignored artifacts (not in GitHub):** `artifacts/` (4 JSON files from local runs) and `backend/data/topic14.db`

---

## 12. Limitations and Improvements

Ordered by importance:

1. **Missing live provider evidence (highest priority):** Run all 5 tasks in `mode="live"` with server-side `ANTHROPIC_API_KEY` and `OPENAI_API_KEY` and archive sanitized artifacts/tables.
2. **Ephemeral serverless storage & in-process background tasks:** Vercel `/tmp` SQLite/artifacts reset on cold starts, and `BackgroundTasks` are not durable across restarts. Replace `db.py` with PostgreSQL (e.g., Neon), artifacts with Blob/S3, and live jobs with a durable worker queue.
3. **No authentication, rate limiting, or restricted CORS:** Required before exposing live provider keys on a public deployment (currently safe only because live keys are unset).
4. **Tool exceptions terminate rather than returning `is_error: true`:** Wrapping tool execution to send structured `is_error: true` tool results would let Claude self-recover on recoverable tool errors.
5. **Heuristic token estimator & hardcoded `max_tokens=512`:** Replace `(len + 3) // 4` with a real tokenizer/token-counting endpoint and make output token limits configurable via env vars.
6. **No database migrations:** Add Alembic before evolving schemas beyond the initial two tables.
7. **Stretch Task (Topic 1 integration):** Integrate `backend/app/providers.py` / `tools.py` once the Topic 1 agent loop repository is available.

---

## 13. Reflection

This implementation isolates all provider-specific behavior behind a backend adapter (`providers.py`) and centralizes cross-cutting safety controls in `guardrails.py`, leaving the browser and CLI strictly responsible for configuration, inspection, and artifact export. Each Topic 14 task preserves the exact provider contract: Claude's top-level `system` parameter (never injected as a `system` role message), multi-turn `tool_use` blocks answered with matching `tool_result` IDs via an allow-listed `word_count` tool with strict JSON Schema validation, explicit branching on `end_turn`, `max_tokens`, and `tool_use`, a 100k-token long-context workflow reporting latency and configurable-rate USD cost from provider-reported token counts, and a ten-prompt Claude/OpenAI comparison generating both structured JSON metrics and a Markdown diff table.

Every run is persisted to SQLite with task, mode, status, inputs, outputs, provider call rows, and structured trace events (`provider_call`, `retry`, `timeout`, `budget_rejected`, `validation_rejected`, `validation_failed`, `tool_execution`, `tool_rejected`, `hop_limit`, and `stop_reason_branch`). Secrets are read solely from environment variables and stripped by a shared redaction helper before any error reaches logs, responses, or saved artifacts. Automated tests verify both success and failure paths for every task using isolated temporary databases and artifacts, plus a static scan confirming no API keys appear in source files.

Key engineering trade-offs and limitations remain transparent. Character-based token estimation is fast for early budget rejection but is not an exact tokenizer count; only provider-reported usage counts represent actual billing evidence. Model pricing changes over time, so rates are configurable via environment variables rather than treated as immutable constants. SQLite and in-process background tasks simplify local execution, whereas a multi-user production deployment would require PostgreSQL, authentication, restricted CORS, a durable worker queue, and live provider acceptance tests executed with server-side credentials. Offline demo runs and `backend/traces/*.json` are explicitly labeled simulated so they cannot be confused with live provider evidence. Publishing live-key outputs and recording the external demo video remain pending submission steps.

---

## 14. Submission Checklist

- [x] Project folder with all source files ([`backend/app/`](backend/app/), [`frontend/`](frontend/), [`main.py`](main.py))
- [x] Exact pinned dependencies ([`backend/requirements.txt`](backend/requirements.txt), [`requirements.txt`](requirements.txt))
- [x] At least three structured JSON traces ([`backend/traces/`](backend/traces/) — simulated)
- [x] Automated test suite passing locally (`59 passed, 1 warning`) and in CI
- [x] `README.md` with setup, CLI/API commands, pasted pytest output, secret scan, and ~300-word reflection *(note: `README.md` currently pastes the `58 passed` run; update to `59 passed` after `9c26a50`)*
- [x] No API keys, tokens, or personal data in repository (`SCANNED_FILES=16 SECRET_HITS=0`)
- [x] Dockerfile, `.dockerignore`, and single GitHub Actions CI/CD workflow ([`.github/workflows/ci-cd.yml`](.github/workflows/ci-cd.yml))
- [x] Public GitHub repository pushed ([`pavan2002-veeraveni/claude-models-in-code`](https://github.com/pavan2002-veeraveni/claude-models-in-code))
- [x] Live Vercel deployment ([`https://claude-models-in-code.vercel.app`](https://claude-models-in-code.vercel.app))
- [ ] **Pending (external):** Live provider execution evidence with real `ANTHROPIC_API_KEY` and `OPENAI_API_KEY`
- [ ] **Pending (external):** Loom / YouTube demo video
- [ ] **Pending (optional):** Supporting PDF/DOCX documentation and Topic 1 Stretch Task integration

---

## 15. Assessor-Facing Summary

- **What works:** The complete FastAPI backend, single-command CLI, vanilla web workbench (with updated desktop typography), SQLite persistence (`:memory:` and file-based with clean connection closing), centralized guardrails, Docker image, GHCR-publishing CI/CD pipeline, and live Vercel production deployment all function cleanly in offline demo mode and under mocked SDK integration/unit tests.
- **What was verified:** `59 / 59` pytest tests passed (`1` upstream Starlette/anyio warning), `compileall` and `node --check` passed, `0` hardcoded keys found across `16` source files, Docker non-root (`UID 10001`) smoke test passed, GitHub Actions passed through `9c26a50` (`52753751485`; `5d97a0d` run `52754251128` queued at write time), and Vercel production (`dpl_DMrUcwk4WASoNWEHxCWdyGmSFAzk`) serves `/` and all `/api/*` routes with zero logged errors.
- **What remains incomplete:** Real live Anthropic/OpenAI API execution artifacts (blocked on user-provided API keys), the Topic 1 Stretch Task, durable cloud persistence/auth (recommended before attaching live keys publicly), the `README.md` pytest snippet update (`58 → 59` passed), and the external Loom/YouTube demo video.
