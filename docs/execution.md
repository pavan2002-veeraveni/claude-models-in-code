# Execution Guide

## 1. Prerequisites

- **Python 3.10+** (verified on Python 3.13.15 locally and Python 3.12-slim in Docker)
- **Optional:** Docker Desktop (to build and run the container)
- **Optional:** `ANTHROPIC_API_KEY` and `OPENAI_API_KEY` (only required for `live` mode; `demo` mode requires no keys)

## 2. Local Setup (Windows PowerShell)

```powershell
cd topic14-assessment-lab\backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Start the server (must run from `backend/` so `sqlite:///./data/topic14.db` resolves to `backend/data/topic14.db`):

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open:
- **Workbench UI:** http://127.0.0.1:8000
- **Interactive API Docs (Swagger):** http://127.0.0.1:8000/docs
- **Health Check:** http://127.0.0.1:8000/api/health

### Optional Live Mode Environment Variables

The application reads **process environment variables directly** (it does not auto-load `.env`). Set keys in your shell before starting Uvicorn:

```powershell
$env:ANTHROPIC_API_KEY = "sk-ant-..."
$env:OPENAI_API_KEY    = "sk-..."

# Optional overrides (defaults shown)
$env:ANTHROPIC_MODEL                = "claude-sonnet-4-20250514"
$env:OPENAI_MODEL                   = "gpt-4.1-mini"
$env:MAX_HOPS                       = "5"
$env:CALL_TIMEOUT_SECONDS           = "20"
$env:MAX_INPUT_TOKENS               = "120000"
$env:ANTHROPIC_INPUT_COST_PER_MTOK  = "3.0"
$env:ANTHROPIC_OUTPUT_COST_PER_MTOK = "15.0"
```

On macOS / Linux (Bash):

```bash
cd topic14-assessment-lab/backend
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
export ANTHROPIC_API_KEY="sk-ant-..."
export OPENAI_API_KEY="sk-..."
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## 3. Running with Docker

Build from the `topic14-assessment-lab/` directory:

```powershell
docker build -t topic14-assessment-lab:local .
```

Run in offline demo mode:

```powershell
docker run --rm -p 8000:8000 topic14-assessment-lab:local
```

Run with live provider keys (passed at runtime, never baked into the image):

```powershell
docker run --rm -p 8000:8000 `
  -e ANTHROPIC_API_KEY="sk-ant-..." `
  -e OPENAI_API_KEY="sk-..." `
  topic14-assessment-lab:local
```

Optional persistent volume mounts for SQLite data and artifacts:

```powershell
docker run --rm -p 8000:8000 `
  -v "${PWD}/data:/app/backend/data" `
  -v "${PWD}/artifacts:/app/artifacts" `
  topic14-assessment-lab:local
```

## 4. Running Each Task via CLI or API

### Single-Command CLI (from `topic14-assessment-lab\backend`)

```powershell
.\.venv\Scripts\python.exe -m app.cli --task sdk --mode demo
.\.venv\Scripts\python.exe -m app.cli --task tools --mode demo --prompt "Count the words: reliable agents validate tool inputs."
.\.venv\Scripts\python.exe -m app.cli --task stop --mode demo
.\.venv\Scripts\python.exe -m app.cli --task long_context --mode demo --document-file path\to\document.txt
.\.venv\Scripts\python.exe -m app.cli --task comparison --mode demo --output ..\artifacts\comparison-demo.json
```

### REST API (PowerShell)

PowerShell examples (replace `"mode":"demo"` with `"mode":"live"` when keys are configured):

```powershell
# Health & task catalog
Invoke-RestMethod http://127.0.0.1:8000/api/health
Invoke-RestMethod http://127.0.0.1:8000/api/tasks

# Task 1 — SDK setup
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/runs `
  -ContentType "application/json" `
  -Body '{"task":"sdk","mode":"demo","prompt":"Reply ready."}'

# Task 2 — Tool use
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/runs `
  -ContentType "application/json" `
  -Body '{"task":"tools","mode":"demo","prompt":"Count the words: reliable agents validate tool inputs."}'

# Task 3 — Stop reasons
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/runs `
  -ContentType "application/json" `
  -Body '{"task":"stop","mode":"demo","prompt":"Reply briefly: ready."}'

# Task 4 — Long context (demo preview; live requires >= 100,000 estimated tokens)
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/runs `
  -ContentType "application/json" `
  -Body '{"task":"long_context","mode":"demo","document":"Sample preview document."}'

# Task 5 — Cross-vendor 10-prompt diff
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/runs `
  -ContentType "application/json" `
  -Body '{"task":"comparison","mode":"demo"}'

# Download artifact JSON for a completed run
Invoke-RestMethod http://127.0.0.1:8000/api/runs/<RUN_ID>/artifact
```

## 5. Running Automated Tests

```powershell
cd topic14-assessment-lab\backend
.\.venv\Scripts\python.exe -m compileall -q app tests
.\.venv\Scripts\python.exe -m pytest -v
```

## 6. Troubleshooting

| Symptom | Cause | Resolution |
|---|---|---|
| `ModuleNotFoundError: No module named 'app'` | Uvicorn launched from repo root instead of `backend/`. | `cd backend` before running `uvicorn app.main:app`. |
| `ANTHROPIC_API_KEY is not configured` | Key not set in server process environment (or set only in `.env`). | Export the key in the shell that starts Uvicorn, then restart the server. |
| `Long context task requires at least 100,000 estimated tokens` | Document shorter than ~400,000 characters in `live` mode. | Provide a ≥ 400,000-character document (≤ 480,000 chars under default `MAX_INPUT_TOKENS=120000`). |
| `Input rejected: estimated ... exceeds configured budget` | Prompt/document exceeds `MAX_INPUT_TOKENS` (or `5,000` for `sdk`/`stop`). | Shorten input or raise `MAX_INPUT_TOKENS`. |
| Port `8000` already in use | Existing server or container bound to port `8000`. | Stop the existing process or pass `--port 8001` (or `-p 8001:8000` for Docker). |
