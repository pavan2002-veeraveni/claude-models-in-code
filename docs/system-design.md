# System Design & Architecture

## 1. Architectural Overview

Topic 14 Assessment Lab separates presentation, request validation, task orchestration, provider-specific SDK calls, safety guardrails, and persistence into focused modules. All provider credentials stay exclusively on the backend.

```mermaid
flowchart LR
    UI["Browser UI\n(frontend/index.html + app.js)"] -->|REST JSON| API["FastAPI App\n(backend/app/main.py)"]
    API --> VAL["Pydantic Request Validation\n(RunRequest)"]
    VAL --> EXEC["Task Orchestrator\n(backend/app/tasks.py)"]
    EXEC --> GR["Guardrails\n(backend/app/guardrails.py)"]
    EXEC -->|demo mode| SIM["Offline Simulation\n(labeled simulated)"]
    EXEC -->|live mode| TOOLS["Allow-listed Tool Loop\n(backend/app/tools.py)"]
    EXEC -->|live mode| PROV["Provider Adapters\n(backend/app/providers.py)"]
    TOOLS --> PROV
    PROV --> CLAUDE["Anthropic Claude API\n(messages.create)"]
    PROV --> OPENAI["OpenAI API\n(responses.create)"]
    EXEC --> DB["SQLite Repository\n(backend/app/db.py)"]
    API --> ART["JSON Artifact Store\n(artifacts/<run_id>.json)"]
```

### Design Principles

- **Provider isolation:** SDK imports, timeouts, retries-disabled settings, and response normalization live solely in `providers.py`.
- **Single source of guardrails:** Token budgeting, secret redaction, output validation, timeout/transient classification, trace construction, and cost calculation live in `guardrails.py`.
- **Explicit demo vs. live separation:** Offline demo runs never call any provider API, carry `"status": "simulated"`, and emit a `"mode"` trace notice so simulated outputs cannot be mistaken for live evidence.
- **Zero-setup local storage:** SQLite runs in-process without external database services. All SQL lives in `db.py`, making a future PostgreSQL adapter a localized swap.
- **Non-blocking live runs:** `mode="live"` runs inside FastAPI `BackgroundTasks`; the browser polls `GET /api/runs/{id}` every second (up to 240 polls) until completion.

## 2. Runtime Execution Flows

### 2.1 Live Request Lifecycle

```mermaid
sequenceDiagram
    actor User
    participant UI as Browser UI
    participant API as FastAPI (main.py)
    participant DB as SQLite (db.py)
    participant Orch as tasks.py / tools.py
    participant SDK as Anthropic / OpenAI

    User->>UI: Select task, mode=live, click Run
    UI->>API: POST /api/runs
    API->>API: Validate RunRequest (task, mode, max_length)
    API->>DB: INSERT runs (status='running')
    API-->>UI: 200 OK { run: { id, status: 'running' } }
    Note over API,Orch: BackgroundTasks runs perform_run()
    API->>Orch: execute(run_id, task, data, 'live')
    Orch->>Orch: enforce_token_budget()
    Orch->>SDK: messages.create / responses.create (timeout, max_retries=0)
    alt Transient error on attempt 1
        Orch->>Orch: log timeout/retry trace, backoff 0.15s
        Orch->>SDK: Retry once (attempt 2)
    end
    SDK-->>Orch: Response + usage + stop_reason
    Orch->>DB: INSERT provider_calls
    Orch->>Orch: validate_model_text() / quarantine if empty
    API->>DB: UPDATE runs (status, result_json, error, completed_at)
    API->>API: Write artifacts/<run_id>.json
    loop Every 1s until terminal status
        UI->>API: GET /api/runs/{id}
        API-->>UI: Run record + provider_calls + traces
    end
```

### 2.2 Tool-Use Agent Cycle (`task = "tools"`, `mode = "live"`)

```mermaid
sequenceDiagram
    participant Agent as run_tool_agent (tools.py)
    participant Claude as Anthropic messages.create
    participant Tool as word_count (allow-listed)

    Agent->>Claude: user prompt + tools=[word_count] + top-level system
    Claude-->>Agent: stop_reason="tool_use", tool_use{id, name, input}
    Agent->>Agent: Verify name == "word_count" & exact schema {"text": str}
    Agent->>Tool: word_count(text)
    Tool-->>Agent: word count string
    Agent->>Claude: assistant content + user[{type:"tool_result", tool_use_id, content}]
    Claude-->>Agent: stop_reason="end_turn", text answer
    Agent->>Agent: validate_model_text(text)
```

- Loop is strictly bounded by `settings.max_hops` (default `5`). Exceeding it logs a `hop_limit` trace and returns `status="incomplete"`, `stop_reason="hop_limit"`.

## 3. Data Model (SQLite)

```mermaid
erDiagram
    RUNS ||--o{ PROVIDER_CALLS : "records"
    RUNS {
        TEXT id PK "UUID4"
        TEXT task "sdk|tools|stop|long_context|comparison"
        TEXT mode "demo|live"
        TEXT status "running|completed|incomplete|failed"
        TEXT input_json "Serialized request payload"
        TEXT result_json "Serialized result + traces"
        TEXT error "Redacted error message (nullable)"
        TEXT created_at "UTC ISO-8601"
        TEXT completed_at "UTC ISO-8601 (nullable)"
    }
    PROVIDER_CALLS {
        INTEGER id PK "AUTOINCREMENT"
        TEXT run_id FK "References RUNS.id"
        TEXT provider "anthropic|openai"
        TEXT model "Model ID used"
        INTEGER latency_ms "Measured wall-clock latency"
        INTEGER input_tokens "Provider-reported (nullable)"
        INTEGER output_tokens "Provider-reported (nullable)"
        TEXT stop_reason "Provider stop reason (nullable)"
        TEXT outcome "success|failed"
    }
```

Indexes:
- `idx_runs_created ON runs(created_at DESC)` for fast run-history listing.
- `idx_calls_run ON provider_calls(run_id)` for fast per-run provider-call joins.

## 4. REST API Contract

| Method | Endpoint | Request | Response | Error Codes |
|---|---|---|---|---|
| `GET` | `/api/health` | — | `{"status":"ok","service":"topic14-assessment-lab"}` | — |
| `GET` | `/api/tasks` | — | `{"tasks":[...],"providers":{"anthropic_configured":bool,"openai_configured":bool}}` | — |
| `GET` | `/api/runs` | — | `{"runs":[...]}` (latest 50) | — |
| `GET` | `/api/runs/{run_id}` | — | Full run object + `input`, `result`, `provider_calls` | `404` if missing |
| `POST` | `/api/runs` | `{"task":str,"mode":"demo"|"live","prompt"?:str<=20000,"document"?:str<=1000000}` | `{"run":{...}}` (`demo` completed synchronously; `live` starts in background) | `422` invalid task/mode/length, `400` demo error |
| `GET` | `/api/runs/{run_id}/artifact` | — | JSON file download (`topic14-{run_id}.json`) | `404` if missing or outside artifact dir |
| `GET` | `/` | — | Static frontend (`frontend/index.html`, `/styles.css`, `/app.js`) | — |

## 5. Path Resolution Layout

`backend/app/main.py` resolves `ROOT = Path(__file__).resolve().parents[2]`:
- Running from `backend/` locally **or** from `/app/backend` inside Docker:
  - `ROOT` → repo root (or `/app`)
  - `WEB` → `<ROOT>/frontend`
  - `artifact_dir` → `<ROOT>/<ARTIFACT_DIR>` (default `<ROOT>/artifacts`)
  - `DATABASE_URL` → `sqlite:///./data/topic14.db` (relative to CWD, i.e., `backend/data/topic14.db`)

## 6. Security Boundaries & Production Caveats

| Control | Current Implementation | Production Upgrade Path |
|---|---|---|
| API key handling | Read exclusively from `os.environ` via `config.py`; never exposed to frontend; redacted via `redact_secrets()` before DB/artifact/error writes. | Use a secrets manager (AWS Secrets Manager / Vault / KMS) + key rotation. |
| Artifact download | DB existence check **plus** `path.resolve().is_relative_to(artifact_root)` defense-in-depth against path traversal. | Object storage (S3/GCS) with signed short-lived URLs. |
| Authentication & CORS | No auth; `allow_origins=["*"]` (intended for local use only). | Add OAuth/JWT auth, RBAC, rate limiting, and explicit origin allow-list. |
| Background execution | In-process FastAPI `BackgroundTasks` (not durable across restarts). | Replace with Celery/RQ/Temporal/Vercel Queues backed by persistent queue storage. |
| Database | SQLite (single-writer local file). | Swap `db.py` to PostgreSQL adapter with connection pooling and retention policies. |
