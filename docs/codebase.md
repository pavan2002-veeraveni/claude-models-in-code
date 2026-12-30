# Codebase Reference

## 1. Directory Structure

```text
topic14-assessment-lab/
├── .dockerignore                  # Excludes secrets, .venv, caches, runtime DB/artifacts
├── .env.example                   # Environment variable template (no secrets)
├── .gitignore                     # Ignores .env, venvs, caches, data/, artifacts/*.json
├── Dockerfile                     # Multi-stage python:3.12-slim non-root container build
├── README.md                      # Setup, usage, test summary, 300-word reflection
├── .github/
│   └── workflows/
│       └── ci-cd.yml              # Single CI/CD pipeline (backend, frontend, docker, GHCR)
├── backend/
│   ├── requirements.txt           # Exact pinned Python dependencies
│   ├── app/
│   │   ├── __init__.py            # Package marker
│   │   ├── __main__.py            # Local entrypoint (uvicorn reload on 127.0.0.1:8000)
│   │   ├── cli.py                 # Single-command CLI runner for all 5 tasks
│   │   ├── config.py              # Frozen Settings dataclass reading env vars
│   │   ├── db.py                  # SQLite schema initialization & CRUD repository
│   │   ├── guardrails.py          # Shared safety, redaction, trace, budget, cost helpers
│   │   ├── main.py                # FastAPI routes, BackgroundTasks, artifact & static serving
│   │   ├── providers.py           # Anthropic & OpenAI SDK client factories & text wrappers
│   │   ├── tasks.py               # Task catalog, 10 prompts, demo & live task orchestrator
│   │   └── tools.py               # Allow-listed word_count tool & bounded tool-use loop
│   ├── tests/
│   │   ├── test_app.py            # 35 isolated API & task integration tests
│   │   └── test_units.py          # 23 focused unit tests (guardrails, providers, db, edge paths)
│   └── traces/
│       ├── sdk-demo.json          # Sample simulated SDK trace
│       ├── stop-reason-demo.json  # Sample simulated stop-reason trace
│       └── tool-demo.json         # Sample simulated tool-use trace
├── frontend/
│   ├── index.html                 # Single-page workbench markup
│   ├── styles.css                 # Application styling
│   └── app.js                     # Task selection, polling, history, trace & artifact UI
└── docs/                          # Project documentation (this folder)
```

## 2. File-by-File Reference

### Backend (`backend/app/`)

| File | Size | Primary Responsibility |
|---|---:|---|
| `config.py` | 1,225 B | Immutable `Settings` dataclass loading DB URL, model names, API keys, hop/timeout/token limits, artifact dir, and per-MTok pricing rates from environment variables. |
| `db.py` | 3,463 B | SQLite adapter (`init_db`, `create_run`, `finish_run`, `record_call`, `get_run`, `list_runs`). Creates `runs` and `provider_calls` tables and indexes idempotently. |
| `guardrails.py` | 2,715 B | Shared cross-cutting controls: `redact_secrets`, `make_trace`, `estimate_tokens`, `enforce_token_budget`, `validate_model_text`, `is_transient_error`, `is_timeout_error`, `calculate_cost_usd`. |
| `main.py` | 4,460 B | FastAPI app with `lifespan` startup hook, CORS middleware, `RunRequest` Pydantic model, `/api/*` endpoints, `perform_run` error/artifact persistence, path-traversal guard, and static mount for `frontend/`. |
| `providers.py` | 2,497 B | Lazy SDK imports (`anthropic_client`, `openai_client`) with `timeout=settings.call_timeout_seconds` and `max_retries=0`. Wrappers `claude_text()` (`messages.create` with top-level `system`) and `openai_text()` (`responses.create`). |
| `tasks.py` | Refactored | Defines `TASKS` (5 task definitions) and `PROMPTS` (exact 10 prompts). Implements `_call()`, `_demo_task()`, `_build_comparison_table()`, and focused per-task live handlers (`_live_sdk`, `_live_tools`, `_live_stop`, `_live_long_context`, `_live_comparison`). |
| `cli.py` | CLI runner | Single-command terminal runner (`python -m app.cli --task <id> --mode <demo|live> [--prompt ...] [--document-file ...] [--output ...]`). |
| `tools.py` | 9,598 B | Defines `TOOLS` JSON schema (`additionalProperties: false`, `maxLength: 20000`), strict `word_count()` implementation, and `run_tool_agent()` bounded multi-turn loop with retry, timeout, failure recording, allow-list enforcement, and validation. |
| `__main__.py` | 86 B | Convenience runner starting `uvicorn` with `reload=True` on `127.0.0.1:8000`. |

### Tests & Sample Traces (`backend/`)

| File | Size | Primary Responsibility |
|---|---:|---|
| `tests/test_app.py` | 24,316 B | 35 pytest integration tests using isolated `tmp_path` SQLite DB and artifact directories; covers API contract, CLI, all 5 tasks (success + failure), guardrails, secret redaction, and source secret scanning. |
| `tests/test_units.py` | Unit suite | 23 focused unit tests covering `guardrails.py`, `providers.py`, `db.py` (including `:memory:` SQLite), `word_count` edge cases, multi-tool turns, and error/quarantine edge branches. |
| `traces/sdk-demo.json` | 259 B | Simulated trace showing top-level `system` parameter validation. |
| `traces/stop-reason-demo.json` | 411 B | Simulated trace showing `end_turn`, `max_tokens`, and `tool_use` branches. |
| `traces/tool-demo.json` | 275 B | Simulated trace showing matching `tool_use_id` linkage for `word_count`. |

### Frontend (`frontend/`)

| File | Size | Primary Responsibility |
|---|---:|---|
| `index.html` | 4,379 B | Dashboard shell: sidebar navigation, KPI cards, task grid, run configuration form, result panel, trace timeline, recent runs, workflow diagram. |
| `styles.css` | 7,562 B | Responsive layout, typography, cards, status pills, trace styling. |
| `app.js` | 4,953 B | API helper, HTML escaping (`esc()`), task selection (toggles prompt vs. long-context document input + live token estimate), run submission, 1s status polling, trace rendering, run history, and JSON artifact download. |

### Packaging & Automation

| File | Size | Primary Responsibility |
|---|---:|---|
| `Dockerfile` | 2,640 B | Two-stage `python:3.12-slim` image with `/opt/venv`, non-root `appuser` (UID `10001`), writable data/artifact dirs, stdlib `HEALTHCHECK`, and `uvicorn --proxy-headers`. |
| `.dockerignore` | 524 B | Excludes secrets, nested `**/.venv/`, caches, runtime DB/artifacts, VCS, and docs. |
| `.github/workflows/ci-cd.yml` | 9,120 B | Single workflow with 4 jobs: `backend-ci`, `frontend-ci`, `docker-ci`, and `publish` (multi-arch GHCR push on `main` / `v*` tags). |

## 3. Pinned Dependencies (`backend/requirements.txt`)

| Package | Version | Purpose |
|---|---|---|
| `fastapi` | `0.115.12` | REST API framework, OpenAPI docs, Pydantic integration, `BackgroundTasks`. |
| `uvicorn[standard]` | `0.34.0` | ASGI server (includes `uvloop`, `httptools`, `watchfiles`, `websockets`, `python-dotenv`, `pyyaml`). |
| `pydantic` | `2.10.6` | Request schema validation (`RunRequest`). |
| `anthropic` | `0.49.0` | Official Anthropic Claude Python SDK (`messages.create`). |
| `openai` | `1.68.2` | Official OpenAI Python SDK (`responses.create`). |
| `pytest` | `8.3.5` | Automated test runner. |
| `httpx` | `0.28.1` | HTTP client used by FastAPI `TestClient` and provider SDKs. |

## 4. Environment Configuration Matrix

All variables are read in `backend/app/config.py`. Note: the app reads **process environment variables directly** and does not auto-load `.env`.

| Variable | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | `None` | Server-side Anthropic API key for live Claude calls. |
| `OPENAI_API_KEY` | `None` | Server-side OpenAI API key for live Task 5 comparison. |
| `ANTHROPIC_MODEL` | `claude-sonnet-4-20250514` | Claude model identifier. |
| `OPENAI_MODEL` | `gpt-4.1-mini` | OpenAI model identifier. |
| `DATABASE_URL` | `sqlite:///./data/topic14.db` | SQLite connection URL (relative to `backend/` CWD). |
| `ARTIFACT_DIR` | `artifacts` | Directory relative to repo root (`ROOT`) for saved JSON run artifacts. |
| `MAX_HOPS` | `5` | Hard cap on tool-use loop iterations in Task 2. |
| `CALL_TIMEOUT_SECONDS` | `20` | Per-request timeout passed to both provider SDK clients. |
| `MAX_INPUT_TOKENS` | `120000` | Estimated input token budget cap enforced across live tasks. |
| `ANTHROPIC_INPUT_COST_PER_MTOK` | `3.0` | Input USD rate per 1M tokens for Task 4 cost estimate. |
| `ANTHROPIC_OUTPUT_COST_PER_MTOK` | `15.0` | Output USD rate per 1M tokens for Task 4 cost estimate. |
| `OPENAI_INPUT_COST_PER_MTOK` | `0.40` | Configured OpenAI input USD rate per 1M tokens. |
| `OPENAI_OUTPUT_COST_PER_MTOK` | `1.60` | Configured OpenAI output USD rate per 1M tokens. |
